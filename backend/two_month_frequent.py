"""
Find patients with 30+ appointments in the past 2 months, and for each,
the time slot they book most often. Times are converted UTC -> IST (+5:30).
Output: two_month_frequent.json
"""
from dotenv import load_dotenv
load_dotenv(".env")

import os
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pymongo import MongoClient
from bson import ObjectId

IST = timezone(timedelta(hours=5, minutes=30))


def main():
    client = MongoClient(os.environ["MONGODB_URI"])
    db = client["stance-dashboard"]

    # --- Determine the window. "Past 2 months" relative to the latest data point. ---
    rng = list(db.appointments.aggregate([
        {"$match": {"appointmentStartTime": {"$type": "date"}}},
        {"$group": {"_id": None,
                    "min": {"$min": "$appointmentStartTime"},
                    "max": {"$max": "$appointmentStartTime"}}},
    ]))
    data_min = rng[0]["min"]
    data_max = rng[0]["max"]
    now = datetime.now(timezone.utc)
    # naive-safe compare
    data_max_aware = data_max.replace(tzinfo=timezone.utc) if data_max.tzinfo is None else data_max
    anchor = min(now, data_max_aware)
    window_start = anchor - timedelta(days=60)
    print(f"Data range: {data_min} -> {data_max}")
    print(f"Now (UTC): {now}")
    print(f"Window: {window_start}  ->  {anchor}  (last 60 days)")

    ws_naive = window_start.replace(tzinfo=None)

    # --- Count appointments per patient in the window ---
    per_patient = list(db.appointments.aggregate([
        {"$match": {
            "appointmentStartTime": {"$gte": ws_naive},
            "patient": {"$exists": True, "$ne": None},
        }},
        {"$group": {"_id": "$patient", "count": {"$sum": 1}}},
        {"$match": {"count": {"$gte": 30}}},
        {"$sort": {"count": -1}},
    ]))
    print(f"Patients with 30+ appointments in window: {len(per_patient)}")

    top = per_patient[:20]

    # centre id -> name lookup
    centre_names = {c["_id"]: c.get("name", "Unknown")
                    for c in db.centers.find({}, {"name": 1})}

    output = []
    for i, row in enumerate(top, 1):
        pid = row["_id"]
        count = row["count"]

        # collect booked times + centres in window for this patient
        appts = db.appointments.find(
            {"patient": pid, "appointmentStartTime": {"$gte": ws_naive}},
            {"appointmentStartTime": 1, "status": 1, "center": 1},
        )
        times = []
        status_counter = Counter()
        centre_counter = Counter()
        times_by_centre = {}
        for a in appts:
            st = a.get("appointmentStartTime")
            status_counter[a.get("status", "UNKNOWN")] += 1
            cen = a.get("center")
            if cen is not None:
                centre_counter[cen] += 1
            if isinstance(st, datetime):
                st_utc = st.replace(tzinfo=timezone.utc) if st.tzinfo is None else st
                ist = st_utc.astimezone(IST)
                hhmm = ist.strftime("%H:%M")
                times.append(hhmm)
                if cen is not None:
                    times_by_centre.setdefault(cen, []).append(hhmm)

        if times:
            tc = Counter(times)
            most_time, most_n = tc.most_common(1)[0]
            top3 = tc.most_common(3)
        else:
            most_time, most_n, top3 = "N/A", 0, []

        # primary centre = the one this patient books at most, + their top slot there
        if centre_counter:
            primary_cid, primary_cnt = centre_counter.most_common(1)[0]
            primary_centre = centre_names.get(primary_cid, "Unknown")
            ct = Counter(times_by_centre.get(primary_cid, []))
            centre_top_time, centre_top_n = ct.most_common(1)[0] if ct else ("N/A", 0)
            centres_used = [
                {"centre": centre_names.get(cid, "Unknown"), "appointments": n}
                for cid, n in centre_counter.most_common()
            ]
        else:
            primary_centre, primary_cnt = "Unknown", 0
            centre_top_time, centre_top_n = "N/A", 0
            centres_used = []

        # resolve name
        name = "Unknown"
        pid_obj = pid if isinstance(pid, ObjectId) else None
        if pid_obj is None:
            try:
                pid_obj = ObjectId(str(pid))
            except Exception:
                pid_obj = None
        user = db.users.find_one({"_id": pid_obj}) if pid_obj else None
        if user:
            prof = user.get("profileData", {}) or {}
            fn = (prof.get("firstName") or "").strip()
            ln = (prof.get("lastName") or "").strip()
            name = (fn + " " + ln).strip() or user.get("name") or "Unknown"

        output.append({
            "rank": i,
            "patientId": str(pid),
            "patientName": name,
            "appointmentsLast2Months": count,
            "mostBookedTimeIST": most_time,
            "timesBookedAtThatSlot": most_n,
            "top3TimesIST": [{"time": t, "count": n} for t, n in top3],
            "primaryCentre": primary_centre,
            "primaryCentreAppointments": primary_cnt,
            "mostBookedTimeAtPrimaryCentreIST": centre_top_time,
            "timesBookedAtPrimaryCentreSlot": centre_top_n,
            "centresUsed": centres_used,
            "statusBreakdown": dict(status_counter),
        })
        print(f"{i:>2}. {name:<30} {count:>4} appts | {most_time} IST ({most_n}x) "
              f"| centre: {primary_centre} ({primary_cnt}) @ {centre_top_time}")

    with open("two_month_frequent.json", "w") as f:
        json.dump({
            "windowStartUTC": window_start.isoformat(),
            "windowEndUTC": anchor.isoformat(),
            "windowDays": 60,
            "criteria": "patients with 30+ appointments in the last 2 months",
            "timezone": "IST (UTC+5:30)",
            "patients": output,
        }, f, indent=2)
    print("\nSaved -> two_month_frequent.json")
    client.close()


if __name__ == "__main__":
    main()
