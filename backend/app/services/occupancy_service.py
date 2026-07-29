from collections import defaultdict
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from bson import ObjectId

from app.database import get_db

IST_OFFSET = timedelta(hours=5, minutes=30)
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


def get_occupancy(center_id=None, consultant_id=None):
    """
    Calculate occupancy % for each time slot per day of week.
    Based on past 14 days of data.
    Returns a grid: time_slot (rows) × day_of_week (Mon-Sat columns) with occupancy %.
    """
    db = get_db()

    # Past 14 days
    now_utc = datetime.utcnow()
    start_utc = now_utc - timedelta(days=14)

    query = {
        "appointmentStartTime": {"$gte": start_utc, "$lt": now_utc},
        "status": {"$in": ["CONFIRMED", "PAID", "SCHEDULED", "COMPLETED", "VISITED"]},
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
        "appointmentStartTime": 1, "status": 1,
    }))

    # Count: how many bookings at each (day_of_week, time_slot) over 14 days
    # And how many of those 14 days had that day_of_week (always 2 weeks = 2 of each day)
    slot_counts = defaultdict(lambda: defaultdict(int))  # time -> day_name -> count
    time_slots_set = set()

    for a in appointments:
        start = a.get("appointmentStartTime")
        if not start:
            continue
        start_ist = start + IST_OFFSET
        hour = start_ist.hour
        if hour < 7 or hour >= 21:
            continue

        time_key = start_ist.strftime("%H:%M")
        day_name = start_ist.strftime("%A")
        if day_name == "Sunday":
            continue

        slot_counts[time_key][day_name] += 1
        time_slots_set.add(time_key)

    # Max capacity per slot: assume max bookings in any slot across the 14 days
    # To calculate %, we need a denominator. Use: max bookings seen in any single slot as 100%
    # Or simpler: divide by 2 (2 weeks = 2 of each day) to get avg per day
    # Then use a reasonable max (e.g., 10 slots per time = full)
    # Better approach: find the max across all slots and normalize to that

    # Find the max booking count for any (time, day) pair
    max_count = 1
    for time_key in slot_counts:
        for day in slot_counts[time_key]:
            if slot_counts[time_key][day] > max_count:
                max_count = slot_counts[time_key][day]

    # Build the grid
    sorted_times = sorted(time_slots_set)
    rows = []

    for time_key in sorted_times:
        h, m = int(time_key.split(":")[0]), int(time_key.split(":")[1])
        period = "AM" if h < 12 else "PM"
        h12 = h % 12 or 12
        display = f"{h12}:{m:02d} {period}"

        cells = {}
        for day in DAYS:
            count = slot_counts[time_key].get(day, 0)
            pct = round((count / max_count * 100) if max_count > 0 else 0)
            cells[day] = {
                "count": count,
                "occupancy": pct,
                "label": f"{pct}%" if count > 0 else "",
            }
        rows.append({
            "timeSlot": time_key,
            "timeDisplay": display,
            "cells": cells,
        })

    return {
        "days": DAYS,
        "schedule": rows,
        "totalSlots": len(rows),
        "periodAnalyzed": "Past 14 days",
        "maxBookingsPerSlot": max_count,
    }


def get_patient_attendance_pattern(patient_id):
    """
    For a specific patient, calculate their Mon-Sat attendance heatmap.
    Shows which day+time they typically attend and their % rate.
    """
    db = get_db()

    appts = list(db.appointments.find(
        {"patient": ObjectId(patient_id), "appointmentStartTime": {"$exists": True, "$ne": None}},
        {"appointmentStartTime": 1, "status": 1}
    ))

    if not appts:
        # Try string ID
        appts = list(db.appointments.find(
            {"patient": patient_id, "appointmentStartTime": {"$exists": True, "$ne": None}},
            {"appointmentStartTime": 1, "status": 1}
        ))

    # Count attendance per (day, time)
    slot_total = defaultdict(lambda: defaultdict(int))
    slot_attended = defaultdict(lambda: defaultdict(int))
    time_slots_set = set()

    for a in appts:
        start = a.get("appointmentStartTime")
        if not start:
            continue
        start_ist = start + IST_OFFSET
        hour = start_ist.hour
        if hour < 7 or hour >= 21:
            continue

        time_key = start_ist.strftime("%H:%M")
        day_name = start_ist.strftime("%A")
        if day_name == "Sunday":
            continue

        slot_total[time_key][day_name] += 1
        if a.get("status") in ["PAID", "COMPLETED", "VISITED"]:
            slot_attended[time_key][day_name] += 1
        time_slots_set.add(time_key)

    sorted_times = sorted(time_slots_set)
    rows = []

    for time_key in sorted_times:
        h, m = int(time_key.split(":")[0]), int(time_key.split(":")[1])
        period = "AM" if h < 12 else "PM"
        h12 = h % 12 or 12
        display = f"{h12}:{m:02d} {period}"

        cells = {}
        for day in DAYS:
            total = slot_total[time_key].get(day, 0)
            attended = slot_attended[time_key].get(day, 0)
            pct = round((attended / total * 100) if total > 0 else 0)
            cells[day] = {
                "total": total,
                "attended": attended,
                "rate": pct,
            }
        rows.append({
            "timeSlot": time_key,
            "timeDisplay": display,
            "cells": cells,
        })

    # Also fetch preferred timing from preferredTimingSlots collection
    preferred_slots = []
    try:
        pts = list(db.preferredTimingSlots.find({"user": ObjectId(patient_id), "isActive": True}))
        if not pts:
            pts = list(db.preferredTimingSlots.find({"user": patient_id, "isActive": True}))
    except Exception:
        pts = []

    for s in pts:
        start = s.get("startTime")
        end = s.get("endTime")
        if start:
            # Convert military to IST 12h (these are already in IST/UTC military format)
            t = str(start).zfill(4)
            h, m = int(t[:2]), int(t[2:])
            # Add IST offset
            m += 30
            if m >= 60:
                m -= 60
                h += 1
            h += 5
            if h >= 24:
                h -= 24
            period = "AM" if h < 12 else "PM"
            h12 = h % 12 or 12
            preferred_slots.append(f"{h12}:{m:02d} {period}")

    return {
        "patientId": patient_id,
        "days": DAYS,
        "pattern": rows,
        "totalAppointments": len(appts),
        "totalAttended": sum(1 for a in appts if a.get("status") in ["PAID", "COMPLETED", "VISITED"]),
        "preferredTimings": preferred_slots,
    }


def get_slot_details(day_name, time_slot, center_id=None, consultant_id=None):
    """
    For a specific day+time slot, get all patients who booked in the past 14 days.
    Returns patient names, attendance %, compliance (first booker).
    """
    db = get_db()

    now_utc = datetime.utcnow()
    start_utc = now_utc - timedelta(days=14)

    query = {
        "appointmentStartTime": {"$gte": start_utc, "$lt": now_utc},
        "status": {"$in": ["CONFIRMED", "PAID", "SCHEDULED", "COMPLETED", "VISITED", "CANCELLED"]},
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
        "patient": 1, "consultant": 1, "appointmentStartTime": 1, "status": 1, "createdAt": 1,
    }))

    # Filter to matching day+time
    matching = []
    for a in appointments:
        start = a.get("appointmentStartTime")
        if not start:
            continue
        start_ist = start + IST_OFFSET
        if start_ist.strftime("%A") == day_name and start_ist.strftime("%H:%M") == time_slot:
            matching.append(a)

    # Get user names
    user_ids = set()
    for a in matching:
        if a.get("patient"): user_ids.add(a["patient"])
        if a.get("consultant"): user_ids.add(a["consultant"])

    names = {}
    for u in db.users.find({"_id": {"$in": list(user_ids)}}, {"profileData": 1}):
        p = u.get("profileData", {})
        names[str(u["_id"])] = f"{p.get('firstName', '')} {p.get('lastName', '')}".strip() or "Unknown"

    # Build patient stats
    patient_stats = defaultdict(lambda: {"total": 0, "attended": 0, "name": "", "consultant": "", "bookedAt": None})
    for a in matching:
        pid = str(a.get("patient", ""))
        patient_stats[pid]["total"] += 1
        patient_stats[pid]["name"] = names.get(pid, "Unknown")
        patient_stats[pid]["consultant"] = names.get(str(a.get("consultant", "")), "Unknown")
        if a.get("status") in ["PAID", "COMPLETED", "VISITED"]:
            patient_stats[pid]["attended"] += 1
        # Track earliest booking
        ca = a.get("createdAt")
        if ca and (patient_stats[pid]["bookedAt"] is None or ca < patient_stats[pid]["bookedAt"]):
            patient_stats[pid]["bookedAt"] = ca

    # Sort by earliest booker first
    results = sorted(patient_stats.values(), key=lambda x: x["bookedAt"] or float("inf"))

    patients = []
    for i, ps in enumerate(results):
        rate = round((ps["attended"] / ps["total"] * 100) if ps["total"] > 0 else 0)
        patients.append({
            "patientName": ps["name"],
            "consultantName": ps["consultant"],
            "attendanceRate": rate,
            "attended": ps["attended"],
            "total": ps["total"],
            "prediction": "likely" if rate >= 70 else ("uncertain" if rate >= 40 else "unlikely"),
            "isFirstBooker": i == 0,
        })

    return {
        "dayName": day_name,
        "timeSlot": time_slot,
        "patients": patients,
        "totalPatients": len(patients),
    }
