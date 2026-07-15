"""
Script to find the top 20 priority patients (most appointments)
Output: name, appointment count, most popular booking time for each patient.

Usage:
    pip install "pymongo[srv]"
    python frequent_patients_report.py
"""

from pymongo import MongoClient
from collections import Counter
from bson import ObjectId
from datetime import datetime
import json
import os


def get_frequent_patients():
    connection_string = os.environ.get("MONGODB_URI", "")
    client = MongoClient(connection_string)
    db = client["stance-dashboard"]

    # --- DIAGNOSTIC ---
    total_count = db.appointments.count_documents({})
    has_start_time = db.appointments.count_documents({"appointmentStartTime": {"$exists": True, "$ne": None}})
    print(f"Total appointments: {total_count}")
    print(f"Appointments with appointmentStartTime: {has_start_time}")

    # Check events collection schema
    sample_event = db.events.find_one()
    if sample_event:
        print(f"\nSample event keys: {list(sample_event.keys())}")
        # Print a few relevant fields
        for key in ["start_time", "startTime", "start", "time", "startDate"]:
            if key in sample_event:
                print(f"  Found '{key}': {sample_event[key]} (type: {type(sample_event[key])})")
    print("-" * 80)

    # --- Get all appointments ---
    all_appointments = list(db.appointments.find(
        {"patient": {"$exists": True, "$ne": None}},
        {"patient": 1, "appointmentStartTime": 1, "event": 1}
    ))
    print(f"Total appointments with patient: {len(all_appointments)}")

    appts_with_time = [a for a in all_appointments if a.get("appointmentStartTime")]
    print(f"Of those, {len(appts_with_time)} have appointmentStartTime")

    # --- Fetch times from events collection ---
    print("\nFetching times from events collection (using start_time field)...")
    event_ids = [a.get("event") for a in all_appointments if a.get("event")]

    # Convert to ObjectId
    oid_list = []
    for eid in event_ids:
        if isinstance(eid, str):
            try:
                oid_list.append(ObjectId(eid))
            except Exception:
                pass
        elif eid is not None:
            oid_list.append(eid)

    # Batch fetch events in chunks to avoid query size limits
    event_times = {}
    chunk_size = 5000
    for i in range(0, len(oid_list), chunk_size):
        chunk = oid_list[i:i + chunk_size]
        events_cursor = db.events.find({"_id": {"$in": chunk}})
        for ev in events_cursor:
            # Try start_time first, then other common names
            start = (
                ev.get("start_time")
                or ev.get("startTime")
                or ev.get("start")
                or ev.get("time")
                or ev.get("appointmentStartTime")
                or ev.get("startDate")
            )
            if start:
                event_times[str(ev["_id"])] = start

    print(f"Fetched {len(event_times)} events with time data")
    if event_times:
        sample_val = list(event_times.values())[0]
        print(f"Sample event time value: {sample_val} (type: {type(sample_val)})")
    print("-" * 80)

    # --- Group by patient ---
    patient_data = {}
    for appt in all_appointments:
        pid = str(appt.get("patient"))
        if pid not in patient_data:
            patient_data[pid] = {"count": 0, "times": []}
        patient_data[pid]["count"] += 1

        # Get time: try appointmentStartTime first, then event lookup
        start_time = appt.get("appointmentStartTime")
        if not start_time:
            event_id = str(appt.get("event", ""))
            start_time = event_times.get(event_id)

        if start_time:
            time_part = extract_time(start_time)
            if time_part:
                patient_data[pid]["times"].append(time_part)

    # Sort by count and get top 20
    sorted_patients = sorted(patient_data.items(), key=lambda x: x[1]["count"], reverse=True)[:20]

    print(f"\nTop 20 patients:\n")
    print("=" * 80)
    print(f"{'#':<4} {'Patient Name':<35} {'Appointments':<15} {'Most Popular Time'}")
    print("=" * 80)

    output = []

    for i, (pid, data) in enumerate(sorted_patients, 1):
        # Get user info
        try:
            user = db.users.find_one({"_id": ObjectId(pid)})
        except Exception:
            user = None

        name = "Unknown"
        if user:
            profile = user.get("profileData", {})
            if profile:
                first_name = profile.get("firstName", "") or ""
                last_name = profile.get("lastName", "") or ""
                name = f"{first_name} {last_name}".strip()
            if not name or name == "":
                name = user.get("name", "Unknown") or "Unknown"

        # Most popular time
        if data["times"]:
            time_counter = Counter(data["times"])
            most_popular_time, time_count = time_counter.most_common(1)[0]
        else:
            most_popular_time = "N/A"
            time_count = 0

        print(f"{i:<4} {name:<35} {data['count']:<15} {most_popular_time} ({time_count} times)")

        output.append({
            "rank": i,
            "patientName": name,
            "totalAppointments": data["count"],
            "mostPopularBookingTime": most_popular_time,
            "timesBookedAtThatSlot": time_count,
        })

    print("=" * 80)

    # Save to JSON
    with open("frequent_patients.json", "w") as f:
        json.dump(output, f, indent=2)

    print(f"\nData saved to frequent_patients.json")
    client.close()
    return output


def extract_time(value):
    """Extract HH:MM time from various formats."""
    try:
        if isinstance(value, datetime):
            return value.strftime("%H:%M")
        elif isinstance(value, (int, float)):
            # Milliseconds timestamp
            dt = datetime.fromtimestamp(value / 1000)
            return dt.strftime("%H:%M")
        elif isinstance(value, str):
            if " " in value:
                return value.split(" ")[1][:5]
            elif "T" in value:
                return value.split("T")[1][:5]
            elif ":" in value:
                return value[:5]
        return None
    except Exception:
        return None


if __name__ == "__main__":
    get_frequent_patients()
