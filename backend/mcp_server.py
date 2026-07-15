#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["fastmcp", "pymongo[srv]"]
# ///
"""
Stance Health MCP Server
Exposes MongoDB tools for the Kiro AI agent to query patient data,
appointments, consultant availability, overlaps, and pricing directly.

Run via uvx: uvx run mcp_server.py
Or via Kiro MCP config (auto-started).
"""

import os
from collections import Counter
from datetime import datetime, timedelta

from bson import ObjectId
from fastmcp import FastMCP
from pymongo import MongoClient

# Init
mcp = FastMCP("Stance Health")

MONGODB_URI = os.environ.get(
    "MONGODB_URI",
    "",  # Set via .env file — never hardcode credentials
)
DB_NAME = "stance-dashboard"
IST_OFFSET = timedelta(hours=5, minutes=30)

_client = None


def get_db():
    global _client
    if _client is None:
        _client = MongoClient(MONGODB_URI)
    return _client[DB_NAME]


def _user_name(user):
    if not user:
        return "Unknown"
    p = user.get("profileData", {})
    name = f"{p.get('firstName', '')} {p.get('lastName', '')}".strip() if p else ""
    return name or user.get("name", "Unknown") or "Unknown"


# ─── TOOLS ────────────────────────────────────────────────────────────────────


@mcp.tool()
def search_patients(query: str, limit: int = 10) -> list:
    """Search patients by name, email, or phone. Returns matching patients with IDs."""
    db = get_db()
    regex = {"$regex": query, "$options": "i"}
    results = list(db.users.find(
        {"userType": "PATIENT", "$or": [
            {"profileData.firstName": regex},
            {"profileData.lastName": regex},
            {"email": regex},
            {"phone": regex},
        ]},
        {"profileData": 1, "email": 1, "phone": 1},
    ).limit(limit))

    return [{
        "patientId": str(u["_id"]),
        "name": _user_name(u),
        "email": u.get("email", ""),
        "phone": u.get("phone", ""),
    } for u in results]


@mcp.tool()
def get_patient_appointments(patient_id: str, limit: int = 20) -> dict:
    """Get recent appointments for a specific patient with details."""
    db = get_db()
    appts = list(db.appointments.find(
        {"patient": ObjectId(patient_id)},
        {"appointmentStartTime": 1, "appointmentEndTime": 1, "consultant": 1, "status": 1, "center": 1, "treatment": 1},
    ).sort("appointmentStartTime", -1).limit(limit))

    # Get consultant names
    cons_ids = list(set(a.get("consultant") for a in appts if a.get("consultant")))
    cons_map = {}
    if cons_ids:
        for u in db.users.find({"_id": {"$in": cons_ids}}, {"profileData": 1}):
            cons_map[str(u["_id"])] = _user_name(u)

    results = []
    for a in appts:
        start = a.get("appointmentStartTime")
        start_ist = (start + IST_OFFSET).strftime("%Y-%m-%d %I:%M %p") if start else "N/A"
        results.append({
            "date": start_ist,
            "consultant": cons_map.get(str(a.get("consultant", "")), "Unknown"),
            "status": a.get("status", ""),
        })

    return {"patientId": patient_id, "totalFound": len(results), "appointments": results}


@mcp.tool()
def get_patient_stats(patient_id: str) -> dict:
    """Get full stats for a patient: total appointments, preferred time, preferred consultant."""
    db = get_db()
    user = db.users.find_one({"_id": ObjectId(patient_id)})
    if not user:
        return {"error": "Patient not found"}

    appts = list(db.appointments.find(
        {"patient": ObjectId(patient_id)},
        {"appointmentStartTime": 1, "consultant": 1, "createdAt": 1},
    ))

    # Preferred time
    times = []
    consultants = []
    for a in appts:
        ast = a.get("appointmentStartTime")
        if ast and hasattr(ast, "strftime"):
            ist = ast + IST_OFFSET
            times.append(ist.strftime("%I:%M %p"))
        c = a.get("consultant")
        if c:
            consultants.append(str(c))

    pref_time = Counter(times).most_common(1)[0][0] if times else "N/A"
    pref_cons_id = Counter(consultants).most_common(1)[0][0] if consultants else None
    pref_cons_name = "N/A"
    if pref_cons_id:
        cu = db.users.find_one({"_id": ObjectId(pref_cons_id)}, {"profileData": 1})
        pref_cons_name = _user_name(cu)

    return {
        "patientId": patient_id,
        "name": _user_name(user),
        "totalAppointments": len(appts),
        "preferredTime": pref_time,
        "preferredConsultant": pref_cons_name,
    }


@mcp.tool()
def list_consultants() -> list:
    """List all active consultants."""
    db = get_db()
    consultants = list(db.users.find(
        {"userType": "CONSULTANT", "isActive": True},
        {"profileData": 1, "email": 1},
    ))
    return [{"id": str(c["_id"]), "name": _user_name(c), "email": c.get("email", "")} for c in consultants]


@mcp.tool()
def list_centers() -> list:
    """List all active centers."""
    db = get_db()
    centers = list(db.centers.find({"isActive": True}, {"name": 1, "address": 1}))
    return [{"id": str(c["_id"]), "name": c.get("name", "")} for c in centers]


@mcp.tool()
def get_consultant_availability(consultant_id: str) -> dict:
    """Get a consultant's availability windows from events."""
    db = get_db()
    events = list(db.events.find({
        "eventType": "AVAILABILITY",
        "host": ObjectId(consultant_id),
        "isActive": True,
    }))

    windows = []
    for ev in events:
        start = ev.get("startTime")
        end = ev.get("endTime")
        if start and end:
            # Convert UTC military to IST
            def to_ist(m):
                t = str(m).zfill(4)
                h, mi = int(t[:2]), int(t[2:])
                mi += 30
                if mi >= 60:
                    mi -= 60
                    h += 1
                h += 5
                if h >= 24:
                    h -= 24
                p = "AM" if h < 12 else "PM"
                return f"{h % 12 or 12}:{mi:02d} {p}"

            windows.append({"start": to_ist(start), "end": to_ist(end), "title": ev.get("title", "")})

    user = db.users.find_one({"_id": ObjectId(consultant_id)}, {"profileData": 1})
    return {"consultant": _user_name(user), "windows": windows}


@mcp.tool()
def check_overlaps(min_patients: int = 3, limit: int = 20) -> dict:
    """
    Find appointment slots where multiple patients compete for the same consultant+time.
    Returns slots with overlap count and surge pricing info.
    """
    db = get_db()
    appts = list(db.appointments.find(
        {"appointmentStartTime": {"$exists": True, "$ne": None}, "status": {"$in": ["CONFIRMED", "PAID", "SCHEDULED", "COMPLETED"]}},
        {"patient": 1, "consultant": 1, "appointmentStartTime": 1},
    ))

    # Group by consultant + time slot
    slot_groups = {}
    for a in appts:
        start = a.get("appointmentStartTime")
        if not start:
            continue
        ist = start + IST_OFFSET
        key = f"{ist.strftime('%Y-%m-%d')}|{ist.strftime('%H:%M')}|{str(a.get('consultant', ''))}"
        if key not in slot_groups:
            slot_groups[key] = []
        slot_groups[key].append(str(a.get("patient", "")))

    # Filter by threshold
    overlaps = []
    for key, patients in slot_groups.items():
        if len(patients) >= min_patients:
            parts = key.split("|")
            overlaps.append({
                "date": parts[0],
                "time": parts[1],
                "consultantId": parts[2],
                "patientCount": len(patients),
                "surgeMultiplier": 3,
            })

    overlaps.sort(key=lambda x: x["patientCount"], reverse=True)
    return {
        "totalOverlapSlots": len(overlaps),
        "totalPatientsAffected": sum(o["patientCount"] for o in overlaps),
        "overlaps": overlaps[:limit],
    }


@mcp.tool()
def get_appointments_for_date(date: str, center_id: str = "") -> dict:
    """
    Get all appointments for a specific date (format: YYYY-MM-DD).
    Optionally filter by center.
    """
    db = get_db()
    try:
        day = datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        return {"error": "Invalid date format. Use YYYY-MM-DD"}

    day_start_utc = day - IST_OFFSET
    day_end_utc = day_start_utc + timedelta(days=1)

    query = {"appointmentStartTime": {"$gte": day_start_utc, "$lt": day_end_utc}}
    if center_id:
        query["center"] = ObjectId(center_id)

    appts = list(db.appointments.find(query, {
        "patient": 1, "consultant": 1, "appointmentStartTime": 1, "status": 1,
    }))

    # Get names
    user_ids = set()
    for a in appts:
        if a.get("patient"):
            user_ids.add(a["patient"])
        if a.get("consultant"):
            user_ids.add(a["consultant"])
    names = {}
    for u in db.users.find({"_id": {"$in": list(user_ids)}}, {"profileData": 1}):
        names[str(u["_id"])] = _user_name(u)

    results = []
    for a in appts:
        start = a.get("appointmentStartTime")
        ist = (start + IST_OFFSET).strftime("%I:%M %p") if start else "?"
        results.append({
            "time": ist,
            "patient": names.get(str(a.get("patient", "")), "Unknown"),
            "consultant": names.get(str(a.get("consultant", "")), "Unknown"),
            "status": a.get("status", ""),
        })

    results.sort(key=lambda x: x["time"])
    return {"date": date, "count": len(results), "appointments": results}


@mcp.tool()
def db_stats() -> dict:
    """Get overall database statistics."""
    db = get_db()
    return {
        "totalPatients": db.users.count_documents({"userType": "PATIENT"}),
        "totalConsultants": db.users.count_documents({"userType": "CONSULTANT"}),
        "totalAppointments": db.appointments.estimated_document_count(),
        "totalCenters": db.centers.count_documents({"isActive": True}),
        "totalEvents": db.events.estimated_document_count(),
    }


if __name__ == "__main__":
    mcp.run()
