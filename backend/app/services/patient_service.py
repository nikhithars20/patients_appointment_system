from collections import Counter
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from bson import ObjectId

from app.database import get_db


# Module-level cache for computed patient data
_patient_cache = None  # type: Optional[Dict[str, Any]]
_cache_timestamp = None  # type: Optional[datetime]
CACHE_TTL_SECONDS = 300  # Refresh every 5 minutes (was 60s)

# Time range cutoffs (in days)
TIME_RANGES = {
    "past1Week": 7,
    "past2Months": 60,
    "past3Months": 90,
    "past6Months": 180,
}


def extract_time(value):
    # type: () -> Optional[str]
    """Extract time in 12-hour IST format (hh:mm AM/PM). DB stores UTC, we add +5:30."""
    IST_OFFSET = timedelta(hours=5, minutes=30)

    try:
        if isinstance(value, datetime):
            ist = value + IST_OFFSET
            return ist.strftime("%I:%M %p")
        elif isinstance(value, (int, float)):
            dt = datetime.utcfromtimestamp(value / 1000) + IST_OFFSET
            return dt.strftime("%I:%M %p")
        elif isinstance(value, str):
            time_str = None
            if " " in value:
                time_str = value.split(" ")[1][:5]
            elif "T" in value:
                time_str = value.split("T")[1][:5]
            elif ":" in value:
                time_str = value[:5]
            if time_str:
                h, m = int(time_str.split(":")[0]), int(time_str.split(":")[1])
                # Add 5:30 for IST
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
        return None
    except Exception:
        return None


def _build_patient_cache():
    """
    Build a complete in-memory index of ALL patients and their appointment stats.
    This runs once and caches for CACHE_TTL_SECONDS.
    """
    global _patient_cache, _cache_timestamp

    db = get_db()

    # Only query the 3 active centers
    from bson import ObjectId as _OID
    CENTERS = [
        _OID("688092ed7110183bb855bbb7"),  # Indiranagar
        _OID("68468dd74aa11d735edd5d64"),  # Whitefield
        _OID("6825aaa0d6f864397d730519"),  # HSR Layout
    ]

    # Fetch all appointments from the 3 centers
    all_appointments = list(db.appointments.find(
        {"patient": {"$exists": True, "$ne": None}, "center": {"$in": CENTERS}},
        {"patient": 1, "appointmentStartTime": 1, "event": 1, "createdAt": 1, "consultant": 1}
    ))

    # Check if we need events for times
    appts_with_time = [a for a in all_appointments if a.get("appointmentStartTime")]
    use_events = len(appts_with_time) < len(all_appointments) * 0.5

    # Fetch event times if needed
    event_times = {}  # type: Dict[str, Any]
    if use_events:
        event_ids = [a.get("event") for a in all_appointments if a.get("event")]
        oid_list = []
        for eid in event_ids:
            if isinstance(eid, str):
                try:
                    oid_list.append(ObjectId(eid))
                except Exception:
                    pass
            elif eid is not None:
                oid_list.append(eid)

        chunk_size = 5000
        for i in range(0, len(oid_list), chunk_size):
            chunk = oid_list[i:i + chunk_size]
            for ev in db.events.find({"_id": {"$in": chunk}}):
                start = (
                    ev.get("startTime")
                    or ev.get("start_time")
                    or ev.get("start")
                    or ev.get("time")
                    or ev.get("appointmentStartTime")
                    or ev.get("startDate")
                )
                if start:
                    event_times[str(ev["_id"])] = start

    # Compute time range cutoffs in milliseconds
    now = datetime.now()
    range_cutoffs_ms = {}  # type: Dict[str, float]
    for key, days in TIME_RANGES.items():
        range_cutoffs_ms[key] = (now - timedelta(days=days)).timestamp() * 1000

    # Group by patient
    patient_data = {}  # type: Dict[str, Dict]
    for appt in all_appointments:
        pid = str(appt.get("patient"))
        if pid not in patient_data:
            patient_data[pid] = {
                "count": 0, "times": [], "consultants": [],
                "past1Week": 0, "past2Months": 0, "past3Months": 0, "past6Months": 0,
            }
        patient_data[pid]["count"] += 1

        # Count appointments per time range
        created_at = appt.get("createdAt")
        if created_at is not None:
            try:
                ts = float(created_at)
                for key, cutoff_ms in range_cutoffs_ms.items():
                    if ts >= cutoff_ms:
                        patient_data[pid][key] += 1
            except (TypeError, ValueError):
                pass

        # Track consultant
        cons_id = appt.get("consultant")
        if cons_id:
            patient_data[pid]["consultants"].append(str(cons_id))

        start_time = appt.get("appointmentStartTime")
        if not start_time and use_events:
            event_id = str(appt.get("event", ""))
            start_time = event_times.get(event_id)

        if start_time:
            time_part = extract_time(start_time)
            if time_part:
                patient_data[pid]["times"].append(time_part)

    # Sort ALL patients by count descending and assign ranks
    sorted_patients = sorted(
        patient_data.items(),
        key=lambda x: x[1]["count"],
        reverse=True
    )

    # Batch-fetch ALL users at once (much faster than individual lookups)
    all_patient_ids = [pid for pid, _ in sorted_patients]
    oid_list = []
    for pid in all_patient_ids:
        try:
            oid_list.append(ObjectId(pid))
        except Exception:
            pass

    users_map = {}  # type: Dict[str, Dict]
    chunk_size = 5000
    for i in range(0, len(oid_list), chunk_size):
        chunk = oid_list[i:i + chunk_size]
        for user in db.users.find({"_id": {"$in": chunk}}, {"profileData.firstName": 1, "profileData.lastName": 1, "name": 1, "email": 1, "phone": 1}):
            users_map[str(user["_id"])] = user

    # Batch-fetch consultant names for preferred consultant feature
    all_cons_ids = set()
    for _, pdata in sorted_patients:
        all_cons_ids.update(pdata.get("consultants", []))
    cons_oid_list = []
    for cid in all_cons_ids:
        try:
            cons_oid_list.append(ObjectId(cid))
        except Exception:
            pass
    consultants_name_map = {}  # type: Dict[str, str]
    for i in range(0, len(cons_oid_list), chunk_size):
        chunk = cons_oid_list[i:i + chunk_size]
        for u in db.users.find({"_id": {"$in": chunk}}, {"profileData": 1, "name": 1}):
            p = u.get("profileData", {})
            cn = f"{p.get('firstName', '')} {p.get('lastName', '')}".strip() if p else ""
            if not cn:
                cn = u.get("name", "Unknown") or "Unknown"
            consultants_name_map[str(u["_id"])] = cn

    # Build enriched patient list
    patients_indexed = []  # type: List[Dict]
    all_times_combined = []

    for rank, (pid, data) in enumerate(sorted_patients, 1):
        user = users_map.get(pid)

        name = "Unknown"
        email = ""
        phone = ""
        if user:
            profile = user.get("profileData", {})
            if profile:
                first_name = profile.get("firstName", "") or ""
                last_name = profile.get("lastName", "") or ""
                name = f"{first_name} {last_name}".strip()
            if not name:
                name = user.get("name", "Unknown") or "Unknown"
            email = user.get("email", "") or ""
            phone = user.get("phone", "") or ""

        if data["times"]:
            time_counter = Counter(data["times"])
            most_popular_time, time_count = time_counter.most_common(1)[0]
            all_times_combined.extend(data["times"])
        else:
            most_popular_time = "N/A"
            time_count = 0

        # Preferred consultant
        pref_cons_name = "N/A"
        pref_cons_id = ""
        pref_cons_visits = 0
        if data["consultants"]:
            cc = Counter(data["consultants"])
            top_cid, pref_cons_visits = cc.most_common(1)[0]
            pref_cons_name = consultants_name_map.get(top_cid, "Unknown")
            pref_cons_id = top_cid

        patients_indexed.append({
            "rank": rank,
            "patientId": pid,
            "patientName": name,
            "email": email,
            "phone": phone,
            "totalAppointments": data["count"],
            "mostPopularBookingTime": most_popular_time,
            "timesBookedAtThatSlot": time_count,
            "allTimeSlots": dict(Counter(data["times"])) if data["times"] else {},
            "preferredConsultant": pref_cons_name,
            "preferredConsultantId": pref_cons_id,
            "consultantVisits": pref_cons_visits,
            "past1Week": data["past1Week"],
            "past2Months": data["past2Months"],
            "past3Months": data["past3Months"],
            "past6Months": data["past6Months"],
        })

    # Global summary
    overall_counter = Counter(all_times_combined)
    top_times = overall_counter.most_common(10)

    summary = {
        "totalPatientsInDB": len(patients_indexed),
        "totalAppointmentsInDB": len(all_appointments),
        "overallPeakTime": top_times[0][0] if top_times else "N/A",
        "overallPeakTimeCount": top_times[0][1] if top_times else 0,
        "averageAppointments": (
            round(sum(p["totalAppointments"] for p in patients_indexed) / len(patients_indexed))
            if patients_indexed else 0
        ),
        "top10TimeSlots": [{"time": t, "count": c} for t, c in top_times],
        "generatedAt": datetime.now().isoformat(),
    }

    _patient_cache = {
        "patients": patients_indexed,
        "summary": summary,
    }
    _cache_timestamp = datetime.now()
    return _patient_cache


def _get_cache():
    """Get cached data, rebuild if stale."""
    global _patient_cache, _cache_timestamp
    if _patient_cache is None or _cache_timestamp is None:
        return _build_patient_cache()
    elapsed = (datetime.now() - _cache_timestamp).total_seconds()
    if elapsed > CACHE_TTL_SECONDS:
        return _build_patient_cache()
    return _patient_cache


def get_patients_paginated(
    page: int = 1,
    page_size: int = 50,
    search: str = "",
    sort_by: str = "rank",
    sort_dir: str = "asc",
    min_appointments: int = 0,
) -> Dict:
    """
    Enterprise endpoint: paginated, searchable, sortable list of ALL patients.
    """
    cache = _get_cache()
    patients = cache["patients"]
    summary = cache["summary"]

    # Filter by search
    if search:
        q = search.lower()
        patients = [p for p in patients if q in p["patientName"].lower() or q in p.get("email", "").lower() or q in p.get("phone", "")]

    # Filter by min appointments
    if min_appointments > 0:
        patients = [p for p in patients if p["totalAppointments"] >= min_appointments]

    # Sort
    valid_sort_keys = ["rank", "patientName", "totalAppointments", "mostPopularBookingTime", "timesBookedAtThatSlot", "preferredConsultant", "past1Week", "past2Months", "past3Months", "past6Months"]
    if sort_by not in valid_sort_keys:
        sort_by = "rank"

    reverse = sort_dir == "desc"
    patients = sorted(patients, key=lambda p: p.get(sort_by, ""), reverse=reverse)

    # Pagination
    total_filtered = len(patients)
    total_pages = max(1, (total_filtered + page_size - 1) // page_size)
    start = (page - 1) * page_size
    end = start + page_size
    page_patients = patients[start:end]

    return {
        "patients": page_patients,
        "pagination": {
            "page": page,
            "pageSize": page_size,
            "totalPatients": total_filtered,
            "totalPages": total_pages,
            "hasNext": page < total_pages,
            "hasPrev": page > 1,
        },
        "summary": summary,
    }


def get_all_patients_ranked(limit: int = 20) -> dict:
    """
    Legacy endpoint: top N patients (backwards compatible).
    """
    cache = _get_cache()
    patients = cache["patients"][:limit]
    summary = dict(cache["summary"])
    summary["totalPatientsAnalyzed"] = len(patients)
    return {"patients": patients, "summary": summary}


def get_patient_detail(patient_id: str):
    # type: (str) -> Optional[Dict]
    """Get detailed appointment breakdown for a single patient."""
    db = get_db()

    try:
        user = db.users.find_one({"_id": ObjectId(patient_id)})
    except Exception:
        return None

    if not user:
        return None

    # Get all appointments for this patient
    appointments = list(db.appointments.find(
        {"patient": patient_id},
        {"appointmentStartTime": 1, "event": 1, "status": 1, "createdAt": 1, "treatment": 1}
    ))

    if not appointments:
        appointments = list(db.appointments.find(
            {"patient": ObjectId(patient_id)},
            {"appointmentStartTime": 1, "event": 1, "status": 1, "createdAt": 1, "treatment": 1}
        ))

    times = []
    statuses = []
    for appt in appointments:
        start_time = appt.get("appointmentStartTime")
        if start_time:
            t = extract_time(start_time)
            if t:
                times.append(t)
        status = appt.get("status")
        if status:
            statuses.append(status)

    profile = user.get("profileData", {})
    name = "Unknown"
    if profile:
        first_name = profile.get("firstName", "") or ""
        last_name = profile.get("lastName", "") or ""
        name = f"{first_name} {last_name}".strip()
    if not name:
        name = user.get("name", "Unknown") or "Unknown"

    time_distribution = dict(Counter(times))
    status_distribution = dict(Counter(statuses))

    return {
        "patientId": patient_id,
        "patientName": name,
        "email": user.get("email", "") or "",
        "phone": user.get("phone", "") or "",
        "totalAppointments": len(appointments),
        "timeDistribution": time_distribution,
        "statusDistribution": status_distribution,
        "mostPopularBookingTime": (
            Counter(times).most_common(1)[0][0] if times else "N/A"
        ),
    }


def invalidate_cache():
    """Force cache refresh on next request."""
    global _patient_cache, _cache_timestamp
    _patient_cache = None
    _cache_timestamp = None
