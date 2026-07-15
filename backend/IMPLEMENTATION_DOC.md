# Priority Patients Report — Implementation Document

## Overview

This system identifies the **top 20 priority patients** (by appointment frequency) from the Stance Health dashboard database and determines the **most popular booking time slot** for each patient. The goal is to understand scheduling patterns of high-engagement patients to optimize clinic availability.

---

## Problem Statement

Given a MongoDB database with patients, appointments, and events:
- Find the 20 patients who have booked the most appointments
- For each patient, determine which time slot (HH:MM) they book most often
- Output a clean JSON report with name, appointment count, and preferred time

---

## Data Architecture

### Database: `stance-dashboard` (MongoDB Atlas)

#### Collections Used:

| Collection | Purpose | Key Fields |
|------------|---------|------------|
| `appointments` | Tracks all patient bookings | `_id`, `patient` (ref to users), `event` (ref to events), `appointmentStartTime`, `createdAt` |
| `users` | Patient/consultant profiles | `_id`, `profileData.firstName`, `profileData.lastName`, `email`, `phone` |
| `events` | Calendar events linked to appointments | `_id`, `start_time` (booking time slot) |

### Data Relationships:
```
appointments.patient  →  users._id
appointments.event    →  events._id
```

### Key Data Observations:
- `createdAt` is stored as **milliseconds timestamp** (not a Date object)
- `appointmentStartTime` exists in schema but is **not populated on all documents**
- Actual booking time is stored in the **`events` collection** via `start_time` field
- `patient` field stores ObjectId references as strings

---

## Algorithm / Flow

```
┌─────────────────────────────────────────────────────┐
│  START                                              │
└─────────────────────┬───────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────┐
│  1. CONNECT to MongoDB Atlas                        │
│     Database: stance-dashboard                      │
└─────────────────────┬───────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────┐
│  2. FETCH all appointments                          │
│     - Filter: patient field exists and is not null  │
│     - Project: patient, appointmentStartTime, event │
└─────────────────────┬───────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────┐
│  3. FETCH event times from events collection        │
│     - Collect all event IDs from appointments       │
│     - Batch query events in chunks of 5000          │
│     - Extract start_time from each event            │
│     - Build lookup map: {event_id: start_time}      │
└─────────────────────┬───────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────┐
│  4. GROUP appointments by patient                   │
│     For each appointment:                           │
│       - Increment patient's appointment count       │
│       - Get time from appointmentStartTime OR       │
│         fall back to events lookup                  │
│       - Extract HH:MM and add to patient's times[]  │
└─────────────────────┬───────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────┐
│  5. SORT patients by appointment count (descending) │
│     Take top 20                                     │
└─────────────────────┬───────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────┐
│  6. For each of the top 20 patients:                │
│     - Lookup user profile from users collection     │
│     - Extract name from profileData                 │
│     - Count frequency of each time slot             │
│     - Identify the most common time (mode)          │
└─────────────────────┬───────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────┐
│  7. OUTPUT                                          │
│     - Print formatted table to console              │
│     - Save JSON file: frequent_patients.json        │
└─────────────────────┴───────────────────────────────┘
```

---

## Time Extraction Logic

The `extract_time()` function handles multiple formats:

| Input Type | Example | Output |
|-----------|---------|--------|
| `datetime` object | `datetime(2024, 9, 17, 11, 45)` | `"11:45"` |
| Milliseconds timestamp | `1726573500000` | `"11:45"` |
| String with space | `"2024-09-17 11:45:00"` | `"11:45"` |
| ISO string | `"2024-09-17T11:45:00Z"` | `"11:45"` |
| Time string | `"11:45:00"` | `"11:45"` |

---

## Output Format (JSON)

```json
[
  {
    "rank": 1,
    "patientName": "John Doe",
    "totalAppointments": 350,
    "mostPopularBookingTime": "10:30",
    "timesBookedAtThatSlot": 45
  },
  {
    "rank": 2,
    "patientName": "Jane Smith",
    "totalAppointments": 320,
    "mostPopularBookingTime": "14:00",
    "timesBookedAtThatSlot": 38
  }
]
```

---

## Tech Stack

| Component | Technology |
|-----------|-----------|
| Database | MongoDB Atlas |
| Language | Python 3 |
| DB Driver | pymongo[srv] |
| Data Processing | collections.Counter |
| Output | JSON |

---

## How to Run

```bash
cd /Users/nikhithars/Desktop/stance_health
pip install "pymongo[srv]"
python3 frequent_patients_report.py
```

---

## File Structure

```
stance_health/
├── frequent_patients_report.py   # Main script
├── frequent_patients.json        # Output data (generated)
└── IMPLEMENTATION_DOC.md         # This document
```

---

## Limitations & Notes

1. **Time field availability** — `appointmentStartTime` is not always populated; falls back to events collection
2. **All-time data** — Currently queries all appointments (no date filter) to find priority customers
3. **Name fallback** — Tries `profileData.firstName + lastName`, then falls back to top-level `name` field
4. **Performance** — Loads all appointments into memory; for very large datasets, consider streaming/pagination

---

## Future Enhancements

- Add date range filter (e.g., last 3 months, last 6 months)
- Include appointment status filter (only PAID/COMPLETED)
- Add center/clinic breakdown
- Track trends over time (is the patient booking more or less?)
- Build a frontend dashboard (see prompt below)

---

## Frontend Prompt

See `FRONTEND_PROMPT.md` for a ready-to-use prompt to build a React dashboard for this data.
