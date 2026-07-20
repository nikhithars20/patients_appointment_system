from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from bson import ObjectId

from app.database import get_db


IST_OFFSET = timedelta(hours=5, minutes=30)


def _military_to_ist_12h(military_str):
    """Convert UTC military time string (e.g., '1530') to IST 12h format '09:00 PM'."""
    try:
        t = str(military_str).zfill(4)
        h = int(t[:2])
        m = int(t[2:])
        # Add IST offset: +5 hours 30 minutes
        m += 30
        if m >= 60:
            m -= 60
            h += 1
        h += 5
        if h >= 24:
            h -= 24
        period = "AM" if h < 12 else "PM"
        h12 = h % 12
        if h12 == 0:
            h12 = 12
        return f"{h12:02d}:{m:02d} {period}"
    except Exception:
        return str(military_str)


def _military_to_minutes(military_str):
    """Convert UTC military '1530' to IST minutes from midnight."""
    try:
        t = str(military_str).zfill(4)
        h = int(t[:2])
        m = int(t[2:])
        # Add IST offset
        m += 30
        if m >= 60:
            m -= 60
            h += 1
        h += 5
        if h >= 24:
            h -= 24
        return h * 60 + m
    except Exception:
        return 0


def get_consultants():
    """Get all active consultants."""
    db = get_db()
    consultants = list(db.users.find(
        {"userType": "CONSULTANT", "isActive": True},
        {"profileData": 1, "email": 1, "phone": 1}
    ))

    result = []
    for c in consultants:
        profile = c.get("profileData", {})
        name = f"{profile.get('firstName', '')} {profile.get('lastName', '')}".strip()
        result.append({
            "consultantId": str(c["_id"]),
            "name": name or "Unknown",
            "email": c.get("email", ""),
            "phone": c.get("phone", ""),
        })
    return result


def get_available_slots(consultant_id, patient_id=None):
    """
    Get available time slots for a consultant.
    Returns slots from AVAILABILITY events where the consultant is the host.
    Also identifies the patient's preferred time (most booked slot).

    Returns 4 suggested slots:
      - 1st: Patient's preferred time (highlighted)
      - 2nd-4th: Other available free times
    """
    db = get_db()

    # Get consultant's availability events
    availability_events = list(db.events.find({
        "eventType": "AVAILABILITY",
        "host": ObjectId(consultant_id),
        "isActive": True,
    }))

    # Also try with string host
    if not availability_events:
        availability_events = list(db.events.find({
            "eventType": "AVAILABILITY",
            "host": consultant_id,
            "isActive": True,
        }))

    # Extract all available time windows
    available_windows = []
    for ev in availability_events:
        start = ev.get("startTime")
        end = ev.get("endTime")
        if start and end:
            available_windows.append({
                "startTime": str(start),
                "endTime": str(end),
                "startDisplay": _military_to_ist_12h(start),
                "endDisplay": _military_to_ist_12h(end),
                "title": ev.get("title", ""),
                "isRecurring": bool(ev.get("recurrenceRule")),
            })

    # Generate 30-min slot options from available windows
    all_slots = []
    for window in available_windows:
        start_min = _military_to_minutes(window["startTime"])
        end_min = _military_to_minutes(window["endTime"])
        current = start_min
        while current + 30 <= end_min:
            h = current // 60
            m = current % 60
            military = f"{h:02d}{m:02d}"
            all_slots.append({
                "time": military,
                "display": _military_to_ist_12h(military),
                "minutes": current,
            })
            current += 30

    # Remove duplicates and sort
    seen = set()
    unique_slots = []
    for s in sorted(all_slots, key=lambda x: x["minutes"]):
        if s["time"] not in seen:
            seen.add(s["time"])
            unique_slots.append(s)

    # Get existing appointments for this consultant to find busy times
    now_ms = datetime.utcnow().timestamp() * 1000
    booked_appts = list(db.appointments.find({
        "consultant": ObjectId(consultant_id),
        "status": {"$in": ["CONFIRMED", "PAID", "SCHEDULED"]},
        "createdAt": {"$gte": now_ms - 7 * 24 * 3600 * 1000},  # past week
    }, {"appointmentStartTime": 1}))

    # Get booked times to filter out
    booked_times = set()
    for appt in booked_appts:
        ast = appt.get("appointmentStartTime")
        if ast and hasattr(ast, "strftime"):
            # Convert UTC to IST for comparison with IST-based slots
            ist = ast + IST_OFFSET
            h = ist.hour
            m = ist.minute
            booked_times.add(f"{h:02d}{m:02d}")

    # Mark free slots
    free_slots = [s for s in unique_slots if s["time"] not in booked_times]

    # Get patient's preferred time if patient_id provided
    patient_preferred = None
    if patient_id:
        # Find patient's most common booking time from history
        patient_appts = list(db.appointments.find(
            {"patient": patient_id, "appointmentStartTime": {"$exists": True, "$ne": None}},
            {"appointmentStartTime": 1}
        ))
        if not patient_appts:
            try:
                patient_appts = list(db.appointments.find(
                    {"patient": ObjectId(patient_id), "appointmentStartTime": {"$exists": True, "$ne": None}},
                    {"appointmentStartTime": 1}
                ))
            except Exception:
                pass

        time_counts = {}
        for a in patient_appts:
            ast = a.get("appointmentStartTime")
            if ast and hasattr(ast, "strftime"):
                # Convert UTC to IST
                ist = ast + IST_OFFSET
                key = f"{ist.hour:02d}{ist.minute:02d}"
                time_counts[key] = time_counts.get(key, 0) + 1

        if time_counts:
            patient_preferred = max(time_counts, key=time_counts.get)

    # Build 4 suggested slots
    suggestions = []

    # 1st: Patient's preferred time (if available)
    if patient_preferred:
        pref_slot = next((s for s in free_slots if s["time"] == patient_preferred), None)
        if pref_slot:
            suggestions.append({
                "time": pref_slot["time"],
                "display": pref_slot["display"],
                "isPreferred": True,
                "label": "Your preferred time",
            })

    # Fill remaining with other free slots (up to 4 total)
    for s in free_slots:
        if len(suggestions) >= 4:
            break
        if s["time"] != patient_preferred:
            suggestions.append({
                "time": s["time"],
                "display": s["display"],
                "isPreferred": False,
                "label": "Available",
            })

    # If preferred wasn't in free slots, still show it as first option
    if patient_preferred and not any(s.get("isPreferred") for s in suggestions):
        suggestions.insert(0, {
            "time": patient_preferred,
            "display": _military_to_ist_12h(patient_preferred),
            "isPreferred": True,
            "label": "Your preferred time (may need confirmation)",
        })
        suggestions = suggestions[:4]

    # Proactive surge: count how many patients are at each time slot today/upcoming
    # This tells the booking user "this slot is crowded — 2x price"
    slot_demand = {}  # time -> count of patients at that time across all consultants
    all_appts_at_time = list(db.appointments.find({
        "appointmentStartTime": {"$exists": True, "$ne": None},
        "status": {"$in": ["CONFIRMED", "PAID", "SCHEDULED"]},
    }, {"appointmentStartTime": 1}))
    for appt in all_appts_at_time:
        ast = appt.get("appointmentStartTime")
        if ast and hasattr(ast, "strftime"):
            t = ast.strftime("%H:%M")
            # Convert to military for matching
            h, m = int(t.split(":")[0]), int(t.split(":")[1])
            mil = f"{h:02d}{m:02d}"
            slot_demand[mil] = slot_demand.get(mil, 0) + 1

    # Add surge info to each free slot
    SURGE_THRESHOLD = 2
    SURGE_MULT = 2
    enriched_free_slots = []
    for s in free_slots:
        demand = slot_demand.get(s["time"], 0)
        is_surging = demand >= SURGE_THRESHOLD
        enriched_free_slots.append({
            "time": s["time"],
            "display": s["display"],
            "demand": demand,
            "isSurging": is_surging,
            "surgeMultiplier": SURGE_MULT if is_surging else 1,
            "label": f"High demand ({demand} booked)" if is_surging else "Available",
        })

    # Also enrich suggestions with surge info
    for sg in suggestions:
        demand = slot_demand.get(sg["time"], 0)
        sg["demand"] = demand
        sg["isSurging"] = demand >= SURGE_THRESHOLD
        sg["surgeMultiplier"] = SURGE_MULT if demand >= SURGE_THRESHOLD else 1

    return {
        "consultantId": consultant_id,
        "suggestions": suggestions,
        "allFreeSlots": enriched_free_slots,
        "availabilityWindows": available_windows,
        "totalFreeSlots": len(free_slots),
        "patientPreferredTime": _military_to_ist_12h(patient_preferred) if patient_preferred else None,
        "patientRequestedSlots": _get_patient_preferred_slots(db, patient_id) if patient_id else [],
        "surgeThreshold": SURGE_THRESHOLD,
        "surgeMultiplier": SURGE_MULT,
    }


def _get_patient_preferred_slots(db, patient_id):
    """
    Fetch the patient's preferred timing slots from the preferredTimingSlots collection.
    These are what the patient has explicitly set as their desired times.
    """
    # Try ObjectId first, then string
    queries = [
        {"user": ObjectId(patient_id)} if len(str(patient_id)) == 24 else {"user": patient_id},
        {"user": str(patient_id)},
    ]

    slots = []
    for q in queries:
        slots = list(db.preferredTimingSlots.find(q))
        if slots:
            break

    # Filter to active only (handle both bool and string)
    active_slots = [s for s in slots if s.get("isActive") in [True, "True", "true"]]
    if not active_slots:
        active_slots = slots  # If no active filter matches, show all

    result = []
    for s in active_slots:
        start = s.get("startTime")
        end = s.get("endTime")
        if start:
            result.append({
                "startTime": str(start),
                "endTime": str(end) if end else "",
                "startDisplay": _military_to_ist_12h(start),
                "endDisplay": _military_to_ist_12h(end) if end else "",
                "priority": s.get("priority", 0),
                "isRecurring": s.get("isRecurring") in [True, "True", "true"],
            })
    # Sort by priority
    result.sort(key=lambda x: x.get("priority", 99))
    return result
