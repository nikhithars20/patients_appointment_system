from dotenv import load_dotenv
load_dotenv(".env")
import os
from pymongo import MongoClient
from bson import ObjectId

client = MongoClient(os.environ["MONGODB_URI"])
db = client["stance-dashboard"]

kora = "680b56b1da414f00216f5634"
for form in [kora, ObjectId(kora)]:
    total = db.appointments.count_documents({"center": form})
    paid = db.appointments.count_documents({"center": form, "status": "PAID"})
    print(f"center={form!r} ({type(form).__name__}): total={total}, paid={paid}")

# what does a HSR appointment store in center? check type
a = db.appointments.find_one({"center": ObjectId("6825aaa0d6f864397d730519")})
print("HSR sample center field type:", type(a["center"]).__name__ if a else "none")

# latest appointment date for kora
latest = list(db.appointments.aggregate([
    {"$match": {"center": ObjectId(kora)}},
    {"$group": {"_id": "$status", "n": {"$sum": 1}, "max": {"$max": "$appointmentStartTime"}}},
]))
print("Koramangala by status:", latest)
client.close()
