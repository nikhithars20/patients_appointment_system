import json
from urllib.request import urlopen

# Test with Divya Sampath
d = json.loads(urlopen("http://localhost:8000/api/schedule?consultantId=683ad9902ef0a37bee0e2711").read())
print(f"Week: {d['week']['label']}")
print(f"Total slots: {d['totalSlots']}")
print(f"Total appointments: {d['totalAppointments']}")
print(f"\nSchedule ({len(d['schedule'])} time slots):")
for row in d["schedule"][:5]:
    print(f"\n  {row['timeDisplay']}:")
    for day, patients in row["cells"].items():
        if patients:
            names = [f"{p['patientName']} ({p['attendanceRate']}% - {p['prediction']})" for p in patients]
            print(f"    {day}: {', '.join(names)}")
