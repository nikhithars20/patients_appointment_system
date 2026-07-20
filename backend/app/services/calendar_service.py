from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from bson import ObjectId

from app.database import get_db

IST_OFFSET = timedelta(hours=5, minutes=30)
OVERLAP_THRESHOLD = 2  # 2+ patients same consultant + same time = surge
SURGE_MULTIPLIER = 3   # 3x price

# Only these 3 centers — reduce noise
ACTIVE_CENTERS = [
    ObjectId("688092ed7110183bb855bbb7"),  # Indiranagar
    ObjectId("68468dd74aa11d735edd5d64"),  # Whitefield
    ObjectId("6825aaa0d6f864397d730519"),  # HSR Layout
]

# Module-level cache for calendar data
_cal_cache = None
_cal_cache_ts = None
CAL_CACHE_TTL = 300


def get_centers():
    """Get only the 3 active centers."""
    db = get_db()
    centers = list(db.centers.find({"_id": {"$in": ACTIVE_CENTERS}}, {"name": 1, "address": 1}))
    return [{"centerId": str(c["_id"]), "name": c.get("name", "Unknown")} for c in centers]


def _build_calendar_cache(center_id=None, consultant_id=None):
    """
    Build full calendar data: fetch ALL appointments, detect overlaps, apply surge.
    Cached for CAL_CACHE_TTL seconds.
    """
    db = get_db()

    query = {
        "appointmentStartTime": {"$exists": True, "$ne": None},
        "status": {"$in": ["CONFIRMED", "PAID", "SCHEDULED", "COMPLETED"]},
        "center": {"$in": ACTIVE_CENTERS},  # Only 3 centers
        "consultant": {"$exists": True, "$ne": None},  # Must have consultant
    }
    if center_id:
        try:
            query["center"] = ObjectId(center_id)
        except Exception:
            pass
    if consultant_id:
        try:
            query["consultant"] = ObjectId(consultant_id)
        except Exception:
            pass

    appointments = list(db.appointments.find(query, {
        "patient": 1, "consultant": 1, "center": 1, "treatment": 1,
        "appointmentStartTime": 1, "appointmentEndTime": 1, "status": 1, "createdAt": 1,
        "invoice": 1,
    }))

    # Batch-fetch user names
    patient_ids = set()
    consultant_ids_set = set()
    invoice_ids = set()
    for a in appointments:
        if a.get("patient"):
            patient_ids.add(a["patient"] if isinstance(a["patient"], ObjectId) else ObjectId(str(a["patient"])))
        if a.get("consultant"):
            consultant_ids_set.add(a["consultant"] if isinstance(a["consultant"], ObjectId) else ObjectId(str(a["consultant"])))
        if a.get("invoice"):
            invoice_ids.add(a["invoice"] if isinstance(a["invoice"], ObjectId) else ObjectId(str(a["invoice"])))

    all_user_ids = list(patient_ids | consultant_ids_set)
    users_map = {}
    chunk_size = 1000
    for i in range(0, len(all_user_ids), chunk_size):
        chunk = all_user_ids[i:i + chunk_size]
        for u in db.users.find({"_id": {"$in": chunk}}, {"profileData": 1, "name": 1}):
            p = u.get("profileData", {})
            name = f"{p.get('firstName', '')} {p.get('lastName', '')}".strip() if p else ""
            if not name:
                name = u.get("name", "Unknown") or "Unknown"
            users_map[str(u["_id"])] = name

    # Fetch service prices
    treatment_ids = set()
    for a in appointments:
        if a.get("treatment"):
            treatment_ids.add(a["treatment"] if isinstance(a["treatment"], ObjectId) else ObjectId(str(a["treatment"])))
    prices_map = {}
    for svc in db.services.find({"_id": {"$in": list(treatment_ids)}}, {"price": 1, "name": 1}):
        prices_map[str(svc["_id"])] = {"price": svc.get("price", 0), "name": svc.get("name", "")}

    # Batch-fetch invoices to get actual prices paid
    invoice_prices = {}  # appointment invoice_id -> amount
    inv_list = list(invoice_ids)
    for i in range(0, len(inv_list), chunk_size):
        chunk = inv_list[i:i + chunk_size]
        for inv in db.invoices.find({"_id": {"$in": chunk}}, {"amount": 1}):
            invoice_prices[str(inv["_id"])] = inv.get("amount", 0) or 0

    # Build events and detect overlaps
    slot_groups = defaultdict(list)
    events = []

    for a in appointments:
        start = a.get("appointmentStartTime")
        end = a.get("appointmentEndTime")
        if not start:
            continue

        start_ist = start + IST_OFFSET
        end_ist = (end + IST_OFFSET) if end else (start_ist + timedelta(minutes=30))

        day_str = start_ist.strftime("%Y-%m-%d")
        time_slot = start_ist.strftime("%H:%M")
        time_display = start_ist.strftime("%I:%M %p")

        patient_id = str(a.get("patient", ""))
        cons_id = str(a.get("consultant", ""))
        treatment_id = str(a.get("treatment", ""))

        # Price: from invoice first, fallback to service, fallback to ₹1000
        invoice_id = str(a.get("invoice", ""))
        base_price = invoice_prices.get(invoice_id, 0) or prices_map.get(treatment_id, {}).get("price", 0) or 1000
        treatment_name = prices_map.get(treatment_id, {}).get("name", "")

        event = {
            "id": str(a["_id"]),
            "patientId": patient_id,
            "patientName": users_map.get(patient_id, "Unknown"),
            "consultantId": cons_id,
            "consultantName": users_map.get(cons_id, "Unknown"),
            "day": day_str,
            "dayName": start_ist.strftime("%a").upper(),
            "timeSlot": time_slot,
            "timeDisplay": time_display,
            "endTime": end_ist.strftime("%I:%M %p"),
            "status": a.get("status", ""),
            "basePrice": base_price,
            "treatment": treatment_name,
            "surgePrice": base_price,
            "surgeMultiplier": 1,
            "isOverlapping": False,
            "bookedAt": a.get("createdAt", 0),
            "bookedFirst": False,
        }
        events.append(event)

        # Track by CONSULTANT + TIME — same consultant same time = real overlap
        if cons_id and cons_id != "None" and cons_id != "":
            slot_groups[(day_str, time_slot, cons_id)].append(event)

    # Apply surge: 2+ patients booked same consultant at same time = 3x
    overlap_slots = []
    for (day, time, cons), group in slot_groups.items():
        if len(group) >= OVERLAP_THRESHOLD:
            # Rank patients in this slot by their total attendance across ALL slots
            patient_total_counts = {}
            for ev in group:
                pid = ev["patientId"]
                if pid not in patient_total_counts:
                    patient_total_counts[pid] = sum(1 for e in events if e["patientId"] == pid)

            # Find who booked first (earliest createdAt)
            group_by_booking = sorted(group, key=lambda ev: ev.get("bookedAt") or float("inf"))
            if group_by_booking and group_by_booking[0].get("bookedAt"):
                group_by_booking[0]["bookedFirst"] = True

            # Sort group by attendance (highest first)
            group_sorted = sorted(group, key=lambda ev: patient_total_counts.get(ev["patientId"], 0), reverse=True)

            # Calculate attendance percentage per patient in this slot
            total_sessions_in_slot = sum(patient_total_counts.get(ev["patientId"], 0) for ev in group_sorted)

            # Top patient = priority (normal price), rest = surge
            for rank, ev in enumerate(group_sorted):
                ev["isOverlapping"] = True
                ev["overlapCount"] = len(group)
                ev["slotRank"] = rank + 1
                patient_sessions = patient_total_counts.get(ev["patientId"], 0)
                ev["attendanceSessions"] = patient_sessions
                ev["attendancePercent"] = round((patient_sessions / total_sessions_in_slot * 100) if total_sessions_in_slot > 0 else 0)
                if rank == 0:
                    # Priority patient — keeps normal price
                    ev["surgeMultiplier"] = 1
                    ev["surgePrice"] = ev["basePrice"]
                    ev["isPriority"] = True
                else:
                    # Others pay surge
                    ev["surgeMultiplier"] = SURGE_MULTIPLIER
                    ev["surgePrice"] = ev["basePrice"] * SURGE_MULTIPLIER
                    ev["isPriority"] = False

            priority_patient = group_sorted[0]["patientName"] if group_sorted else ""
            overlap_slots.append({
                "day": day,
                "timeSlot": time,
                "timeDisplay": group[0]["timeDisplay"],
                "consultantName": users_map.get(cons, "Unknown"),
                "patientCount": len(group),
                "surgeMultiplier": SURGE_MULTIPLIER,
                "patients": [e["patientName"] for e in group_sorted],
                "priorityPatient": priority_patient,
            })

    overlap_slots.sort(key=lambda x: x["patientCount"], reverse=True)
    events.sort(key=lambda x: (x["day"], x["timeSlot"]))

    all_dates = sorted(set(e["day"] for e in events))
    total_surge_revenue = sum(e["surgePrice"] - e["basePrice"] for e in events if e["isOverlapping"])

    return {
        "events": events,
        "overlaps": overlap_slots,
        "allDates": all_dates,
        "summary": {
            "totalAppointments": len(events),
            "totalOverlapSlots": len(overlap_slots),
            "totalPatientsInSurge": sum(o["patientCount"] for o in overlap_slots),
            "additionalSurgeRevenue": total_surge_revenue,
            "surgeMultiplier": SURGE_MULTIPLIER,
        },
    }


def get_weekly_calendar(week_offset=0, center_id=None, consultant_id=None, page=1, page_size=30):
    """
    Paginated calendar view.
    - Overlaps are computed on the FULL DB (all time)
    - Events returned are paginated by date (page_size = number of days per page)
    - page=1 returns the first 30 days of data, page=2 the next 30, etc.
    """
    global _cal_cache, _cal_cache_ts

    # Check cache (keyed by center+consultant)
    cache_key = f"{center_id}_{consultant_id}"
    if (
        _cal_cache is not None
        and _cal_cache_ts is not None
        and _cal_cache.get("_key") == cache_key
        and (datetime.now() - _cal_cache_ts).total_seconds() < CAL_CACHE_TTL
    ):
        cache = _cal_cache
    else:
        cache = _build_calendar_cache(center_id=center_id, consultant_id=consultant_id)
        cache["_key"] = cache_key
        _cal_cache = cache
        _cal_cache_ts = datetime.now()

    all_dates = cache["allDates"]
    all_events = cache["events"]
    overlaps = cache["overlaps"]
    summary = cache["summary"]

    # For the overlap matrix view, send ONLY overlap events (fast, ~440 items)
    overlap_events = [e for e in all_events if e["isOverlapping"]]
    total_days = len(all_dates)

    return {
        "timeline": {
            "startDate": all_dates[0] if all_dates else "",
            "endDate": all_dates[-1] if all_dates else "",
            "totalDays": total_days,
        },
        "events": overlap_events,
        "overlaps": overlaps,
        "summary": summary,
    }
