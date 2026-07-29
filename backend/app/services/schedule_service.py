from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from bson import ObjectId

from app.database import get_db

IST_OFFSET = timedelta(hours=5, minutes=30)


def get_all_centers():
    """Get ALL active centers."""
    db = get_db()
    centers = list(db.centers.find({"isActive": True}, {"name": 1}))
    return [{"centerId": str(c["_id"]), "name": c.get("name", "Unknown")} for c in centers]


def get_schedule(consultant_id=None, center_id=None, week_offset=0):
    """
    Front desk schedule view for a consultant.
    Returns a grid: time slots (rows) × days Mon-Sat (columns).
    Each cell has the patient(s) booked and their compliance prediction.
    """
    db = get_db()

    # Week boundaries (IST)
    now_ist = datetime.utcnow() + IST_OFFSET
    monday = now_ist - timedelta(days=now_ist.weekday()) + timedelta(weeks=week_offset)
    monday = monday.replace(hour=0, minute=0, second=0, microsecond=0)

    # 14 days back for compliance history
    history_start_utc = (monday - timedelta(days=14)) - IST_OFFSET
    week_end_utc = (monday + timedelta(days=6)) - IST_OFFSET

    # Query: appointments from 14 days ago to end of this week
    query = {
        "appointmentStartTime": {"$gte": history_start_utc, "$lt": week_end_utc},
        "status": {"$in": ["CONFIRMED", "PAID", "SCHEDULED", "COMPLETED", "VISITED", "CANCELLED"]},
    }
    if consultant_id:
        try:
            query["consultant"] = ObjectId(consultant_id)
        except Exception:
            pass
    if center_id:
        try:
            query["center"] = ObjectId(center_id)
        except Exception:
            pass

    appointments = list(db.appointments.find(query, {
        "patient": 1, "consultant": 1, "appointmentStartTime": 1,
        "status": 1, "createdAt": 1,
    }))

    # Get patient AND consultant names
    all_user_ids = list(set(
        a.get("patient") or a.get("consultant")
        for a in appointments
        if a.get("patient") or a.get("consultant")
    ))
    # Collect both
    user_id_set = set()
    for a in appointments:
        if a.get("patient"):
            user_id_set.add(a["patient"])
        if a.get("consultant"):
            user_id_set.add(a["consultant"])
    all_user_ids = list(user_id_set)

    patients_map = {}
    chunk = 1000
    for i in range(0, len(all_user_ids), chunk):
        for u in db.users.find({"_id": {"$in": all_user_ids[i:i+chunk]}}, {"profileData": 1}):
            p = u.get("profileData", {})
            name = f"{p.get('firstName', '')} {p.get('lastName', '')}".strip()
            patients_map[str(u["_id"])] = name or "Unknown"

    # Separate: this week vs history (past 14 days)
    monday_utc = monday - IST_OFFSET
    this_week = []
    history = []
    for a in appointments:
        start = a.get("appointmentStartTime")
        if not start:
            continue
        if start >= monday_utc:
            this_week.append(a)
        else:
            history.append(a)

    # Build compliance stats from history: per patient, count attended vs total
    patient_compliance = defaultdict(lambda: {"total": 0, "attended": 0})
    for a in history:
        pid = str(a.get("patient", ""))
        patient_compliance[pid]["total"] += 1
        if a.get("status") in ["PAID", "COMPLETED", "VISITED"]:
            patient_compliance[pid]["attended"] += 1

    # Build the week grid
    days = []
    for i in range(6):  # Mon to Sat
        d = monday + timedelta(days=i)
        days.append({
            "date": d.strftime("%Y-%m-%d"),
            "dayName": d.strftime("%A"),
            "dayShort": d.strftime("%a"),
            "dayNumber": d.day,
            "isToday": d.date() == now_ist.date(),
        })

    # Group this week's appointments by time slot + day
    grid = defaultdict(lambda: defaultdict(list))  # time_slot -> date -> [patients]
    time_slots_set = set()

    for a in this_week:
        start = a.get("appointmentStartTime")
        if not start:
            continue
        start_ist = start + IST_OFFSET
        time_key = start_ist.strftime("%H:%M")
        date_key = start_ist.strftime("%Y-%m-%d")

        # Filter: only clinic hours (7 AM - 9 PM IST)
        hour = start_ist.hour
        if hour < 7 or hour >= 21:
            continue

        pid = str(a.get("patient", ""))
        cons_id = str(a.get("consultant", ""))

        # Compliance prediction
        comp = patient_compliance[pid]
        total = comp["total"]
        attended = comp["attended"]
        rate = round((attended / total * 100) if total > 0 else 50)  # default 50% if no history

        grid[time_key][date_key].append({
            "patientId": pid,
            "patientName": patients_map.get(pid, "Unknown"),
            "consultantId": cons_id,
            "consultantName": patients_map.get(cons_id, "Unknown"),
            "status": a.get("status", ""),
            "attendanceRate": rate,
            "attendedPast14": attended,
            "totalPast14": total,
            "prediction": "likely" if rate >= 70 else ("uncertain" if rate >= 40 else "unlikely"),
            "bookedAt": a.get("createdAt"),
        })
        time_slots_set.add(time_key)

    # Sort time slots
    sorted_times = sorted(time_slots_set)

    # Build response
    schedule_rows = []
    for time_key in sorted_times:
        h, m = int(time_key.split(":")[0]), int(time_key.split(":")[1])
        period = "AM" if h < 12 else "PM"
        h12 = h % 12 or 12
        display = f"{h12}:{m:02d} {period}"

        row = {
            "timeSlot": time_key,
            "timeDisplay": display,
            "cells": {},
        }
        for day in days:
            patients_in_cell = grid[time_key].get(day["date"], [])
            # Sort by booking time (first booker first)
            patients_in_cell.sort(key=lambda x: x.get("bookedAt") or float("inf"))
            row["cells"][day["date"]] = patients_in_cell

        schedule_rows.append(row)

    # Week label
    week_label = f"{days[0]['dayShort']} {days[0]['dayNumber']} — {days[-1]['dayShort']} {days[-1]['dayNumber']}"

    return {
        "week": {
            "label": week_label,
            "days": days,
            "offset": week_offset,
        },
        "schedule": schedule_rows,
        "totalSlots": len(sorted_times),
        "totalAppointments": len(this_week),
    }
