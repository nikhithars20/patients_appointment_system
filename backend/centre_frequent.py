"""
For 3 centres (HSR, Indiranagar, Koramangala) x 3 windows (14/30/60 days):
find the most frequent patients counting ONLY actually-PAID appointments,
and each patient's most-often-booked time slot (converted UTC -> IST +5:30).

Output: centre_frequent.json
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

CENTERS = {
    "HSR Layout": "6825aaa0d6f864397d730519",
    "Indiranagar": "688092ed7110183bb855bbb7",
    "Koramangala": "680b56b1da414f00216f5634",
}
WINDOWS = [14, 30, 60]
TOP_N = 20
PAID_STATUS = "PAID"


def center_match(cid):
    """center field may be stored as ObjectId or string; match both."""
    variants = [cid]
    try:
        variants.append(ObjectId(cid))
    except Exception:
        pass
    return {"$in": variants}


def resolve_name(db, pid):
    pid_obj = pid if isinstance(pid, ObjectId) else None
    if pid_obj is None:
        try:
            pid_obj = ObjectId(str(pid))
        except Exception:
            return "Unknown"
    user = db.users.find_one({"_id": pid_obj})
    if not user:
        return "Unknown"
    prof = user.get("profileData", {}) or {}
    fn = (prof.get("firstName") or "").strip()
    ln = (prof.get("lastName") or "").strip()
    return (fn + " " + ln).strip() or user.get("name") or "Unknown"


def main():
    client = MongoClient(os.environ["MONGODB_URI"])
    db = client["stance-dashboard"]

    # anchor "now" to the latest real paid appointment (ignore future bookings)
    latest = list(db.appointments.aggregate([
        {"$match": {"appointmentStartTime": {"$type": "date"}, "status": PAID_STATUS}},
        {"$group": {"_id": None, "max": {"$max": "$appointmentStartTime"}}},
    ]))
    data_max = latest[0]["max"]
    data_max = data_max.replace(tzinfo=timezone.utc) if data_max.tzinfo is None else data_max
    now = datetime.now(timezone.utc)
    anchor = min(now, data_max)
    print(f"Anchor (end of window, UTC): {anchor}")

    result = {
        "criteria": "only PAID appointments; ranked by paid-appointment count per centre",
        "timezone": "IST (UTC+5:30)",
        "anchorUTC": anchor.isoformat(),
        "centres": {},
    }

    for centre_name, cid in CENTERS.items():
        cmatch = center_match(cid)
        result["centres"][centre_name] = {"centerId": cid, "windows": {}}
        print(f"\n===== {centre_name} =====")

        for days in WINDOWS:
            ws = (anchor - timedelta(days=days)).replace(tzinfo=None)

            per_patient = list(db.appointments.aggregate([
                {"$match": {
                    "status": PAID_STATUS,
                    "center": cmatch,
                    "appointmentStartTime": {"$gte": ws},
                    "patient": {"$exists": True, "$ne": None},
                }},
                {"$group": {"_id": "$patient", "count": {"$sum": 1}}},
                {"$sort": {"count": -1}},
                {"$limit": TOP_N},
            ]))

            patients = []
            for i, row in enumerate(per_patient, 1):
                pid = row["_id"]
                appts = db.appointments.find(
                    {"status": PAID_STATUS, "center": cmatch,
                     "patient": pid, "appointmentStartTime": {"$gte": ws}},
                    {"appointmentStartTime": 1},
                )
                times = []
                for a in appts:
                    st = a.get("appointmentStartTime")
                    if isinstance(st, datetime):
                        st = st.replace(tzinfo=timezone.utc) if st.tzinfo is None else st
                        times.append(st.astimezone(IST).strftime("%H:%M"))
                tc = Counter(times)
                most_time, most_n = (tc.most_common(1)[0] if tc else ("N/A", 0))
                patients.append({
                    "rank": i,
                    "patientId": str(pid),
                    "patientName": resolve_name(db, pid),
                    "paidAppointments": row["count"],
                    "mostBookedTimeIST": most_time,
                    "timesBookedAtThatSlot": most_n,
                    "top3TimesIST": [{"time": t, "count": n} for t, n in tc.most_common(3)],
                })

            result["centres"][centre_name]["windows"][f"last_{days}_days"] = {
                "windowStartUTC": (anchor - timedelta(days=days)).isoformat(),
                "patientCount": len(patients),
                "patients": patients,
            }
            top = patients[0] if patients else None
            print(f"  last {days:>2}d: {len(patients)} patients"
                  + (f" | top: {top['patientName']} ({top['paidAppointments']} paid, "
                     f"most {top['mostBookedTimeIST']} x{top['timesBookedAtThatSlot']})" if top else ""))

    with open("centre_frequent.json", "w") as f:
        json.dump(result, f, indent=2)
    print("\nSaved -> centre_frequent.json")
    client.close()


if __name__ == "__main__":
    main()
