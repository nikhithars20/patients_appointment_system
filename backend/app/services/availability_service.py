"""
Consultant Occupancy & Availability System

Two views:
- Customer view: clean grid showing bookable/unavailable slots
- Consultant/Admin view: occupancy % per slot, ranking, trends

Core math:
  Occupancy%(c, t, W) = Σ booked(c,t,d) / Σ scheduled(c,t,d) × 100
  isFree(c, t, d) = scheduled AND no active appointment

Tie-break: rank free consultants by lowest occupancy (most spare capacity first)
"""

from collections import defaultdict, Counter
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
import re

from bson import ObjectId

from app.database import get_db

IST_OFFSET = timedelta(hours=5, minutes=30)
DAYS_MAP = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
SLOT_DURATION = 45  # minutes per slot (confirmed: sessions run 45 min start->end)
# Canonical 45-min slot ladder is DERIVED from the data: a start time becomes a
# real "slot" (anchor) if its booking count is >= ANCHOR_FRAC of the busiest slot
# (min ANCHOR_FLOOR). Every booking folds into its nearest slot, so non-slots like
# 8:00 (few bookings) collapse into the real 7:45/8:30 slots and are skipped.
ANCHOR_FRAC = 0.15
ANCHOR_FLOOR = 5
# Compliance = the top PAYING customer in a slot (revenue), and a compliant
# customer must have cancelled < paid. PAID_SOME gates the "regular payer" colour.
PAID_SOME = 2           # >= this many paid sessions => treat as a real payer
ACTIVE_STATUSES = ["PAID", "BOOKED", "COMPLETED", "VISITED"]
ATTENDED_STATUSES = ["PAID", "COMPLETED", "VISITED"]
COMPLIANCE_THRESHOLD = 70  # attendance % at/above which a customer is "compliant"


def _parse_recurrence_days(recurrence_rule):
    """Extract weekdays from recurrence rule string like 'BYDAY=MO,TU,WE,TH,FR'"""
    if not recurrence_rule:
        return []
    rule_str = recurrence_rule.get("rrule", "") if isinstance(recurrence_rule, dict) else str(recurrence_rule)
    match = re.search(r"BYDAY=([A-Z,]+)", rule_str)
    if match:
        days = match.group(1).split(",")
        return [DAYS_MAP.get(d.strip(), -1) for d in days if d.strip() in DAYS_MAP]
    return []


def _military_to_minutes(mil):
    """Convert military time (e.g., 830) to minutes from midnight."""
    mil = int(mil)
    return (mil // 100) * 60 + (mil % 100)


def _minutes_to_display(mins):
    """Convert minutes from midnight to '8:30 AM' display."""
    h = mins // 60
    m = mins % 60
    period = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12}:{m:02d} {period}"


def _minutes_to_key(mins):
    """Convert minutes to 'HH:MM' key."""
    h = mins // 60
    m = mins % 60
    return f"{h:02d}:{m:02d}"


def _ms_to_date(ms):
    if not ms:
        return None
    try:
        return datetime.utcfromtimestamp(ms / 1000).date()
    except Exception:
        return None


def _build_availability_index(db, center_oid, host_oids):
    """
    Index AVAILABILITY events per consultant, scoped to a centre (if given).
    Each block: {s, e, days, oneoff, sd, ed, avail}
      - avail=True  -> AVAILABLE block
      - avail=False -> LEAVE / HOLIDAY / UNAVAILABLE / BREAK / MEETING / INTERVIEW
    """
    q = {"eventType": "AVAILABILITY", "isActive": True, "hostType": "USER",
         "host": {"$in": host_oids}}
    if center_oid is not None:
        q["center"] = center_oid
    idx = defaultdict(list)
    if not host_oids:
        return idx
    for ev in db.events.find(q, {"host": 1, "startTime": 1, "endTime": 1,
                                 "recurrenceRule": 1, "isAvailable": 1}):
        rr = ev.get("recurrenceRule") or {}
        rrule = rr.get("rrule", "") if isinstance(rr, dict) else str(rr)
        m = re.search(r"COUNT=(\d+)", rrule or "")
        idx[str(ev.get("host"))].append({
            "s": _military_to_minutes(ev.get("startTime", 700)),
            "e": _military_to_minutes(ev.get("endTime", 2100)),
            "days": set(_parse_recurrence_days(rr)),
            "oneoff": bool(m and m.group(1) == "1"),
            "sd": _ms_to_date(rr.get("startDate")) if isinstance(rr, dict) else None,
            "ed": _ms_to_date(rr.get("endDate")) if isinstance(rr, dict) else None,
            "avail": bool(ev.get("isAvailable")),
        })
    return idx


def _block_applies(b, D):
    """Does an availability block apply on calendar date D?"""
    if b["oneoff"]:
        return b["sd"] == D
    # Respect the date range. Ongoing rosters carry a future end date so they still
    # apply; stale/garbage blocks (incl. inverted sd>ed leave entries) correctly stop.
    if b["sd"] and D < b["sd"]:
        return False
    if b["ed"] and D > b["ed"]:
        return False
    if b["days"]:
        return D.weekday() in b["days"]
    return True


def _is_available_at(blocks, D, minute):
    """
    True if the consultant has an AVAILABLE block covering (D, minute) AND no
    Leave/Unavailable/Break/etc block covering it (blocking overrides win).
    """
    has_avail = has_block = False
    for b in blocks:
        if not (b["s"] <= minute < b["e"]):
            continue
        if not _block_applies(b, D):
            continue
        if b["avail"]:
            has_avail = True
        else:
            has_block = True
    return has_avail and not has_block


def get_consultants_with_division():
    """Get all consultants with their division (Physio/SNC)."""
    db = get_db()
    consultants = list(db.users.find(
        {"userType": "CONSULTANT", "isActive": True},
        {"profileData": 1}
    ))
    result = []
    for c in consultants:
        pd = c.get("profileData", {})
        name = f"{pd.get('firstName', '')} {pd.get('lastName', '')}".strip() or "Unknown"
        designation = pd.get("designation", "") or ""
        # Determine division from designation/specialization
        spec = (pd.get("specialization", "") or "").lower()
        desig_lower = designation.lower()
        if "s&c" in desig_lower or "snc" in desig_lower or "strength" in desig_lower or "conditioning" in desig_lower or "coach" in desig_lower:
            division = "snc"
        else:
            division = "physio"
        result.append({
            "consultantId": str(c["_id"]),
            "name": name,
            "designation": designation,
            "division": division,
        })
    return result


def get_availability_grid(date_str, center_id=None, division=None, window=14):
    """
    Get the full availability grid for a specific date.
    Shows which consultants are scheduled, who's free, and occupancy %.

    Returns: {
        consultants: [...],
        slots: [ { time, display, consultants: [{ id, name, isFree, occupancyPct }] } ]
    }
    """
    db = get_db()

    target_date = datetime.strptime(date_str, "%Y-%m-%d")
    target_weekday = target_date.weekday()  # 0=Mon, 5=Sat
    target_day_name = DAY_NAMES[target_weekday] if target_weekday < 6 else "Sunday"

    # Get all consultants
    all_consultants = get_consultants_with_division()
    if division:
        all_consultants = [c for c in all_consultants if c["division"] == division]
    cons_map = {c["consultantId"]: c for c in all_consultants}

    # Get availability events (roster) for consultants
    cons_oids = [ObjectId(c["consultantId"]) for c in all_consultants]

    avail_query = {
        "eventType": "AVAILABILITY",
        "isActive": True,
        "host": {"$in": cons_oids},
        "hostType": "USER",
    }
    if center_id:
        # Filter by center if specified (some availability is center-specific)
        pass  # Availability events may not have center field, skip for now

    availability_events = list(db.events.find(avail_query))

    # Determine which consultants are scheduled on target_weekday
    # A consultant is "scheduled" if they have an AVAILABILITY event whose recurrence includes this day
    scheduled_consultants = {}  # cons_id -> { startMin, endMin }
    for ev in availability_events:
        host_id = str(ev.get("host", ""))
        if host_id not in cons_map:
            continue
        recurrence = ev.get("recurrenceRule")
        recurrence_days = _parse_recurrence_days(recurrence)

        # If no recurrence, check if it's a one-time event on this date
        if not recurrence_days:
            continue

        if target_weekday in recurrence_days:
            start_min = _military_to_minutes(ev.get("startTime", 700))
            end_min = _military_to_minutes(ev.get("endTime", 2100))
            # Take the widest window if multiple events
            if host_id in scheduled_consultants:
                scheduled_consultants[host_id]["startMin"] = min(scheduled_consultants[host_id]["startMin"], start_min)
                scheduled_consultants[host_id]["endMin"] = max(scheduled_consultants[host_id]["endMin"], end_min)
            else:
                scheduled_consultants[host_id] = {"startMin": start_min, "endMin": end_min}

    # Get appointments for target date (to check who's booked)
    target_start_utc = target_date - IST_OFFSET
    target_end_utc = target_start_utc + timedelta(days=1)

    day_appointments = list(db.appointments.find({
        "appointmentStartTime": {"$gte": target_start_utc, "$lt": target_end_utc},
        "status": {"$in": ["PAID", "BOOKED", "COMPLETED", "VISITED"]},
        "consultant": {"$in": cons_oids},
    }, {"consultant": 1, "appointmentStartTime": 1}))

    # Build booked set: cons_id -> set of time_keys
    booked_slots = defaultdict(set)
    for a in day_appointments:
        cons_id = str(a.get("consultant", ""))
        start = a.get("appointmentStartTime")
        if start:
            start_ist = start + IST_OFFSET
            time_key = _minutes_to_key(start_ist.hour * 60 + start_ist.minute)
            booked_slots[cons_id].add(time_key)

    # Calculate historical occupancy for the window
    window_start_utc = (target_date - timedelta(days=window)) - IST_OFFSET
    window_end_utc = target_start_utc

    hist_appointments = list(db.appointments.find({
        "appointmentStartTime": {"$gte": window_start_utc, "$lt": window_end_utc},
        "status": {"$in": ["PAID", "BOOKED", "COMPLETED", "VISITED", "NO_SHOW"]},
        "consultant": {"$in": cons_oids},
    }, {"consultant": 1, "appointmentStartTime": 1}))

    # Count historical bookings per consultant per time slot
    hist_booked = defaultdict(lambda: defaultdict(int))  # cons_id -> time_key -> count
    hist_scheduled_days = defaultdict(int)  # cons_id -> number of days they were scheduled in window

    for a in hist_appointments:
        cons_id = str(a.get("consultant", ""))
        start = a.get("appointmentStartTime")
        if start:
            start_ist = start + IST_OFFSET
            time_key = _minutes_to_key(start_ist.hour * 60 + start_ist.minute)
            hist_booked[cons_id][time_key] += 1

    # Count scheduled days in window (how many of those W days matched recurrence)
    for cons_id in scheduled_consultants:
        count = 0
        for d in range(window):
            check_date = target_date - timedelta(days=d + 1)
            if check_date.weekday() == target_weekday:
                count += 1
        hist_scheduled_days[cons_id] = max(count, 1)

    # Generate time slots (from earliest start to latest end, in 45-min increments)
    all_starts = [s["startMin"] for s in scheduled_consultants.values()] or [420]
    all_ends = [s["endMin"] for s in scheduled_consultants.values()] or [1260]
    grid_start = min(all_starts)
    grid_end = max(all_ends)

    # Clip to clinic hours
    grid_start = max(grid_start, 420)  # 7 AM
    grid_end = min(grid_end, 1260)  # 9 PM

    slots = []
    current = grid_start
    while current < grid_end:
        time_key = _minutes_to_key(current)
        display = _minutes_to_display(current)

        slot_consultants = []
        for cons_id, sched in scheduled_consultants.items():
            if current >= sched["startMin"] and current < sched["endMin"]:
                is_free = time_key not in booked_slots[cons_id]

                # Occupancy % for this consultant at this slot
                booked_count = hist_booked[cons_id].get(time_key, 0)
                scheduled_count = hist_scheduled_days[cons_id]
                occ_pct = round((booked_count / scheduled_count * 100) if scheduled_count > 0 else 0)

                slot_consultants.append({
                    "consultantId": cons_id,
                    "name": cons_map[cons_id]["name"],
                    "designation": cons_map[cons_id]["designation"],
                    "division": cons_map[cons_id]["division"],
                    "isFree": is_free,
                    "occupancyPct": min(occ_pct, 100),
                })

        # Sort: free first, then by occupancy ascending (most spare capacity first)
        slot_consultants.sort(key=lambda x: (not x["isFree"], x["occupancyPct"]))

        free_count = sum(1 for c in slot_consultants if c["isFree"])
        total_count = len(slot_consultants)

        slots.append({
            "time": time_key,
            "display": display,
            "freeCount": free_count,
            "totalCount": total_count,
            "occupancyPct": round(((total_count - free_count) / total_count * 100) if total_count > 0 else 0),
            "consultants": slot_consultants,
        })

        current += SLOT_DURATION

    return {
        "date": date_str,
        "dayName": target_day_name,
        "window": window,
        "division": division,
        "totalConsultants": len(scheduled_consultants),
        "slots": slots,
    }


def get_weekly_grid(consultant_id=None, center_id=None, division=None, week_offset=0, window=14):
    """
    Weekly occupancy grid: time slots (Y) x Mon-Sat (X), aggregated over the
    last `window` days (typical-week view) because live weeks are sparse.

    Each customer cell carries:
      - occupancyPct  : how full that weekday+slot is over the window
      - patients[]    : distinct customers booking that weekday+slot (with attendance)
      - topCustomer   : the COMPLIANCE customer to keep (highest attendance)

    Each consultant cell carries:
      - occupancyPct  : slot fill across all consultants working it
      - recommended   : the best free consultant (lowest occupancy = most spare)
      - consultants[] : each working consultant with occupancy, isFree, and the
                        customer(s) occupying them at that weekday+slot
    """
    db = get_db()

    # Anchor: end of the lookback window (shiftable by week for historical review)
    now_ist = datetime.utcnow() + IST_OFFSET
    anchor = now_ist + timedelta(weeks=week_offset)
    anchor = anchor.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)

    # Booking window (occupancy + who books the slot)
    window_start_ist = anchor - timedelta(days=window)
    # Attendance history: wider lookback so compliance rates are meaningful
    attend_lookback = max(window, 90)
    attend_start_ist = anchor - timedelta(days=attend_lookback)

    # Future window (next `window` days) for forward-looking occupancy
    future_end_ist = anchor + timedelta(days=window)

    window_start_utc = window_start_ist - IST_OFFSET
    attend_start_utc = attend_start_ist - IST_OFFSET
    anchor_utc = anchor - IST_OFFSET
    future_end_utc = future_end_ist - IST_OFFSET

    # Division -> allowed consultant set + the consultant universe for availability
    cwd = get_consultants_with_division()
    cons_name_map = {c["consultantId"]: c["name"] for c in cwd}
    # allowed_cons = the DIVISION filter (drives which slots/rows appear).
    allowed_cons = None
    if division:
        allowed_cons = {c["consultantId"] for c in cwd if c["division"] == division}
    # A single selected consultant only narrows the numerator (their bookings) and
    # denominator (their availability) — NOT which rows appear. So their empty slots
    # still show up as "free" instead of being dropped.
    selected_con = consultant_id or None
    # universe = the pool we resolve availability (denominator) for.
    if selected_con:
        universe_ids = [selected_con]
    else:
        universe_ids = [c["consultantId"] for c in cwd
                        if (allowed_cons is None or c["consultantId"] in allowed_cons)]
    universe_set = set(universe_ids)
    universe_oids = [ObjectId(x) for x in universe_ids if len(x) == 24]
    center_oid = ObjectId(center_id) if center_id else None

    # Base query for the attendance lookback (superset of the occupancy window).
    # NOTE: we do NOT filter by consultant here — the whole centre/division drives
    # which rows/slots appear; the selected consultant only narrows the numerator
    # (in pass 2) and the availability denominator.
    query = {
        "appointmentStartTime": {"$gte": attend_start_utc, "$lt": future_end_utc},
    }
    if center_id:
        try:
            query["center"] = ObjectId(center_id)
        except Exception:
            pass

    appointments = list(db.appointments.find(query, {
        "patient": 1, "consultant": 1, "appointmentStartTime": 1, "status": 1, "invoice": 1,
    }))

    # Names for patients + consultants
    user_ids = set()
    for a in appointments:
        if a.get("patient"):
            user_ids.add(a["patient"])
        if a.get("consultant"):
            user_ids.add(a["consultant"])
    names = {}
    user_ids_list = list(user_ids)
    for i in range(0, len(user_ids_list), 1000):
        chunk = user_ids_list[i:i + 1000]
        for u in db.users.find({"_id": {"$in": chunk}}, {"profileData": 1}):
            p = u.get("profileData", {})
            names[str(u["_id"])] = f"{p.get('firstName', '')} {p.get('lastName', '')}".strip() or "Unknown"
    # ensure availability-only consultants (no bookings) still have names
    for cid, nm in cons_name_map.items():
        names.setdefault(cid, nm)

    # Attendance + paid/cancelled counts per patient over the wider lookback
    patient_attendance = defaultdict(lambda: {"total": 0, "attended": 0, "cancelled": 0})
    invoice_ids = []
    for a in appointments:
        pid = str(a.get("patient", ""))
        if not pid:
            continue
        patient_attendance[pid]["total"] += 1
        status = a.get("status")
        if status in ATTENDED_STATUSES:
            patient_attendance[pid]["attended"] += 1
        elif status == "CANCELLED":
            patient_attendance[pid]["cancelled"] += 1
        iv = a.get("invoice")
        if iv is not None:
            if isinstance(iv, ObjectId):
                invoice_ids.append(iv)
            elif isinstance(iv, str) and len(iv) == 24:
                try:
                    invoice_ids.append(ObjectId(iv))
                except Exception:
                    pass

    # Revenue per patient = sum of PAID invoice amounts (attributed to invoice.patient)
    patient_revenue = defaultdict(float)
    if invoice_ids:
        uniq = list(set(invoice_ids))
        for i in range(0, len(uniq), 5000):
            chunk = uniq[i:i + 5000]
            for inv in db.invoices.find(
                {"_id": {"$in": chunk}, "status": "PAID"},
                {"amount": 1, "patient": 1},
            ):
                rpid = str(inv.get("patient", ""))
                if rpid:
                    patient_revenue[rpid] += (inv.get("amount") or 0)

    def attendance_rate(pid):
        pa = patient_attendance[pid]
        return round((pa["attended"] / pa["total"] * 100) if pa["total"] > 0 else 50)

    def paid_count(pid):
        return patient_attendance[pid]["attended"]

    def cancelled_count(pid):
        return patient_attendance[pid]["cancelled"]

    def cancellation_rate(pid):
        pa = patient_attendance[pid]
        return round((pa["cancelled"] / pa["total"] * 100) if pa["total"] > 0 else 0)

    def paid_amount(pid):
        return int(patient_revenue.get(pid, 0))

    def payer_prediction(pid):
        # green = pays more than cancels & is a real payer; red = cancels >= pays
        paid = paid_count(pid)
        canc = cancelled_count(pid)
        if paid == 0 and canc == 0:
            return "uncertain"
        if canc >= paid:
            return "unlikely"        # cancelled NOT less than paid -> penalise
        if paid >= PAID_SOME:
            return "likely"
        return "uncertain"

    # Occurrences of each weekday inside the window (denominator multiplier)
    occurrences = max(window // 7, 1)

    # Aggregate the occupancy window by (weekday, time_key).
    # customer_slot[time][day] = { pid: {name, rate, bookings} }
    customer_slot = defaultdict(lambda: defaultdict(dict))
    # cons_slot[time][day] = { cons_id: {bookings, patients: Counter(pid)} }
    cons_slot = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: {"bookings": 0, "patients": Counter()})))
    time_slots_set = set()
    relevant_cons = set()

    # -- Pass 1: collect filtered active bookings (past window + future window) --
    booked_rows = []          # PAST: (day_idx, minute, pid, cons_id, date)
    future_booked_rows = []   # FUTURE: same shape
    raw_time_count = Counter()  # minute_of_day -> PAST active booking count (drives anchors)
    for a in appointments:
        start = a.get("appointmentStartTime")
        if not start:
            continue
        if start < window_start_utc or start >= future_end_utc:
            continue
        if a.get("status") not in ACTIVE_STATUSES:
            continue  # cancelled/no-show don't occupy a slot

        start_ist = start + IST_OFFSET
        hour = start_ist.hour
        if hour < 7 or hour >= 21:
            continue
        day_idx = start_ist.weekday()
        if day_idx > 5:  # skip Sunday
            continue

        cons_id = str(a.get("consultant", ""))
        if allowed_cons is not None and cons_id not in allowed_cons:
            continue

        minute_of_day = hour * 60 + start_ist.minute
        pid = str(a.get("patient", ""))
        row = (day_idx, minute_of_day, pid, cons_id, start_ist.date())
        if start >= anchor_utc:
            future_booked_rows.append(row)   # next-N-days booking
        else:
            booked_rows.append(row)          # last-N-days booking
            raw_time_count[minute_of_day] += 1
            relevant_cons.add(cons_id)

    # -- Derive the canonical 45-min slot ladder from the data and fold strays in.
    # Dominant start times become slots; sparse times (e.g. 8:00) snap to the
    # nearest real slot and thus disappear as their own row. --
    if raw_time_count:
        max_c = max(raw_time_count.values())
        anchor_min = max(ANCHOR_FLOOR, round(ANCHOR_FRAC * max_c))
        anchors = sorted(m for m, c in raw_time_count.items() if c >= anchor_min)
        if not anchors:
            anchors = sorted(raw_time_count)
    else:
        anchors = []

    def snap_to_anchor(minute):
        if not anchors:
            return minute
        return min(anchors, key=lambda am: (abs(am - minute), am))

    # -- Per-SLOT attendance history over the lookback (all statuses) --
    # slot_history[(pid, day_idx, time_key)] = {total, attended}
    # Compliance is judged PER SLOT: did they attend ALL their bookings at this
    # exact weekday+time? (not just overall attendance)
    slot_history = defaultdict(lambda: {"total": 0, "attended": 0})
    for a in appointments:
        start = a.get("appointmentStartTime")
        if not start:
            continue
        st = start + IST_OFFSET
        if st.hour < 7 or st.hour >= 21 or st.weekday() > 5:
            continue
        scid = str(a.get("consultant", ""))
        if allowed_cons is not None and scid not in allowed_cons:
            continue
        spid = str(a.get("patient", ""))
        if not spid:
            continue
        stk = _minutes_to_key(snap_to_anchor(st.hour * 60 + st.minute))
        rec = slot_history[(spid, st.weekday(), stk)]
        rec["total"] += 1
        if a.get("status") in ATTENDED_STATUSES:
            rec["attended"] += 1

    def slot_stats(pid, day_idx, time_key):
        rec = slot_history.get((pid, day_idx, time_key), {"total": 0, "attended": 0})
        total = rec["total"]
        attended = rec["attended"]
        rate = round((attended / total * 100) if total > 0 else 0)
        return total, attended, rate, (total > 0 and attended == total)

    # booked_by_date[(time_key, day_idx)][date] = set of consultant ids booked that date
    booked_by_date = defaultdict(lambda: defaultdict(set))

    # -- Pass 2: aggregate using the snapped (canonical) slot time --
    for day_idx, minute_of_day, pid, cons_id, bk_date in booked_rows:
        slot_min = snap_to_anchor(minute_of_day)
        time_key = _minutes_to_key(slot_min)
        time_slots_set.add(time_key)  # row exists (from division-level bookings)

        # When a single consultant is selected, only THEIR bookings count toward
        # the numerator — other consultants' bookings just define the row/slots.
        if selected_con and cons_id != selected_con:
            continue
        booked_by_date[(time_key, day_idx)][bk_date].add(cons_id)

        # customer aggregation (distinct patient per weekday+slot)
        cust = customer_slot[time_key][day_idx].get(pid)
        if cust is None:
            s_total, s_attended, s_rate, s_compliant = slot_stats(pid, day_idx, time_key)
            customer_slot[time_key][day_idx][pid] = {
                "patientId": pid,
                "patientName": names.get(pid, "Unknown"),
                "consultantName": names.get(cons_id, "Unknown"),
                "attendanceRate": attendance_rate(pid),
                "paidCount": paid_count(pid),
                "cancelledCount": cancelled_count(pid),
                "cancellationRate": cancellation_rate(pid),
                "paidAmount": paid_amount(pid),
                # per-slot attendance (drives compliance for THIS slot)
                "slotTotal": s_total,
                "slotAttended": s_attended,
                "slotAttendanceRate": s_rate,
                "isSlotCompliant": s_compliant,
                "bookings": 1,
            }
        else:
            cust["bookings"] += 1

        # consultant aggregation
        c = cons_slot[time_key][day_idx][cons_id]
        c["bookings"] += 1
        if pid:
            c["patients"][pid] += 1

    # -- Pass 2b: FUTURE bookings (next N days) aggregated the same way --
    future_cons_slot = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))     # time->day->cid->bookings
    future_customer_slot = defaultdict(lambda: defaultdict(dict))                     # time->day->pid->info
    future_booked_by_date = defaultdict(lambda: defaultdict(set))
    for day_idx, minute_of_day, pid, cons_id, bk_date in future_booked_rows:
        time_key = _minutes_to_key(snap_to_anchor(minute_of_day))
        time_slots_set.add(time_key)
        if selected_con and cons_id != selected_con:
            continue
        future_booked_by_date[(time_key, day_idx)][bk_date].add(cons_id)
        future_cons_slot[time_key][day_idx][cons_id] += 1
        fc = future_customer_slot[time_key][day_idx].get(pid)
        if fc is None:
            future_customer_slot[time_key][day_idx][pid] = {
                "patientId": pid,
                "patientName": names.get(pid, "Unknown"),
                "consultantName": names.get(cons_id, "Unknown"),
                "cancellationRate": cancellation_rate(pid),
                "bookings": 1,
            }
        else:
            fc["bookings"] += 1

    # ---- Consultant availability (denominator), centre-scoped + status-aware ----
    avail_idx = _build_availability_index(db, center_oid, universe_oids)

    # actual calendar dates in the PAST occupancy window, grouped by weekday
    weekday_dates = defaultdict(list)
    cur_d = window_start_ist.date()
    end_d = (anchor - timedelta(days=1)).date()
    while cur_d <= end_d:
        if cur_d.weekday() <= 5:
            weekday_dates[cur_d.weekday()].append(cur_d)
        cur_d += timedelta(days=1)

    # actual calendar dates in the FUTURE window, grouped by weekday
    future_dates = defaultdict(list)
    cur_d = anchor.date()
    fend_d = (future_end_ist - timedelta(days=1)).date()
    while cur_d <= fend_d:
        if cur_d.weekday() <= 5:
            future_dates[cur_d.weekday()].append(cur_d)
        cur_d += timedelta(days=1)

    def available_consultants_on(day_idx, minute, dt):
        """Physio/S&C consultants AVAILABLE at this centre on date dt at `minute`,
        plus anyone who actually had a booking that date (gaps in the roster)."""
        aset = {cid for cid in universe_set if _is_available_at(avail_idx.get(cid, []), dt, minute)}
        return aset

    sorted_times = sorted(time_slots_set)

    # Display days: the Mon-Sat of the selected week (for booking context)
    monday = now_ist + timedelta(weeks=week_offset)
    monday = monday - timedelta(days=monday.weekday())
    monday = monday.replace(hour=0, minute=0, second=0, microsecond=0)
    days = []
    for i in range(6):
        d = monday + timedelta(days=i)
        days.append({
            "date": d.strftime("%Y-%m-%d"),
            "dayName": DAY_NAMES[i],
            "dayShort": DAY_NAMES[i][:3],
            "dayNumber": d.day,
        })

    # Build customer + consultant rows
    schedule = []
    consultant_schedule = []

    for time_key in sorted_times:
        display = _minutes_to_display(int(time_key.split(":")[0]) * 60 + int(time_key.split(":")[1]))

        cust_cells = {}
        cons_cells = {}

        minute_of_day = int(time_key.split(":")[0]) * 60 + int(time_key.split(":")[1])

        for day_idx in range(6):
            day_str = str(day_idx)

            cons_here = cons_slot[time_key].get(day_idx, {})
            dates = weekday_dates.get(day_idx, [])
            bbd = booked_by_date.get((time_key, day_idx), {})

            # Denominator = SUM of available consultants on each occurrence date
            # (e.g. 5 on Mon 20 Jul + 4 on Mon 27 Jul = 9). NOT distinct, NOT multiplied.
            capacity = 0
            avail_union = set()
            for dt in dates:
                aset = available_consultants_on(day_idx, minute_of_day, dt)
                aset |= bbd.get(dt, set())         # booked => working even if roster has a gap
                capacity += len(aset)
                avail_union |= aset

            n_occ = len(dates) or 1

            # ---- FUTURE (next N days) capacity + per-consultant bookings ----
            fdates = future_dates.get(day_idx, [])
            fbbd = future_booked_by_date.get((time_key, day_idx), {})
            fcons_here = future_cons_slot[time_key].get(day_idx, {})
            n_future = len(fdates) or 1
            future_capacity = 0
            favail_union = set()
            for dt in fdates:
                aset = available_consultants_on(day_idx, minute_of_day, dt)
                aset |= fbbd.get(dt, set())
                future_capacity += len(aset)
                favail_union |= aset
            future_bookings = sum(fcons_here.values())
            future_slot_occ = min(round((future_bookings / future_capacity) * 100), 100) if future_capacity > 0 else 0

            # union of everyone relevant across past + future
            all_cids = avail_union | set(cons_here.keys()) | favail_union | set(fcons_here.keys())

            # ---- consultant side ----
            slot_consultants = []
            for cid in all_cids:
                info = cons_here.get(cid)
                bookings = info["bookings"] if info else 0
                occ = min(round((bookings / n_occ) * 100), 100)          # PAST %
                fbk = fcons_here.get(cid, 0)
                focc = min(round((fbk / n_future) * 100), 100)           # FUTURE %
                cust_list = [
                    {"patientId": p,
                     "patientName": names.get(p, "Unknown"),
                     "bookings": n,
                     "attendanceRate": attendance_rate(p)}
                    for p, n in (info["patients"].most_common() if info else [])
                ]
                top_cust = cust_list[0]["patientName"] if cust_list else None
                slot_consultants.append({
                    "consultantId": cid,
                    "name": names.get(cid, "Unknown"),
                    "occupancyPct": occ,
                    "futureOccupancyPct": focc,
                    "isFree": occ < 100,
                    "isFutureFree": focc < 100,
                    "customerName": top_cust,
                    "customers": cust_list[:8],
                })
            # Order: most FUTURE-free first (lowest future %), then lowest past %.
            slot_consultants.sort(key=lambda x: (x["futureOccupancyPct"], x["occupancyPct"]))

            total_count = len(all_cids)               # distinct consultants (for display)
            total_bookings = sum((cons_here[c]["bookings"] for c in cons_here), 0)
            slot_occ = min(round((total_bookings / capacity) * 100), 100) if capacity > 0 else 0
            free_count = sum(1 for c in slot_consultants if c["isFree"])
            recommended = next(
                ({"consultantId": c["consultantId"], "name": c["name"], "occupancyPct": c["occupancyPct"]}
                 for c in slot_consultants if c["isFutureFree"]),
                None,
            )
            cons_cells[day_str] = {
                "occupancyPct": slot_occ,
                "futureOccupancyPct": future_slot_occ,
                "numerator": total_bookings,
                "denominator": capacity,
                "futureNumerator": future_bookings,
                "futureDenominator": future_capacity,
                "freeCount": free_count,
                "totalCount": total_count,
                "scheduled": capacity > 0 or future_capacity > 0,
                "recommended": recommended,
                "consultants": slot_consultants[:40],
            }

            # ---- customer side ----
            patients_map = customer_slot[time_key].get(day_idx, {})
            plist = list(patients_map.values())
            fmap = future_customer_slot[time_key].get(day_idx, {})
            # annotate past customers with their FUTURE bookings at this slot
            for p in plist:
                p["futureBookings"] = fmap.get(p["patientId"], {}).get("bookings", 0)
            # add future-only customers (booked ahead, no past booking at this slot)
            existing_ids = {p["patientId"] for p in plist}
            for fpid, finfo in fmap.items():
                if fpid in existing_ids:
                    continue
                plist.append({
                    "patientId": fpid,
                    "patientName": finfo["patientName"],
                    "consultantName": finfo["consultantName"],
                    "attendanceRate": attendance_rate(fpid),
                    "paidCount": paid_count(fpid),
                    "cancelledCount": cancelled_count(fpid),
                    "cancellationRate": cancellation_rate(fpid),
                    "paidAmount": paid_amount(fpid),
                    "slotTotal": 0, "slotAttended": 0, "slotAttendanceRate": 0,
                    "isSlotCompliant": False,
                    "bookings": 0,
                    "futureBookings": finfo["bookings"],
                })
            # Rank: customers with a FUTURE booking sink to the bottom; otherwise by
            # past share, compliance, attendance, revenue.
            plist.sort(
                key=lambda p: (
                    0 if p.get("futureBookings", 0) > 0 else 1,
                    p["bookings"],
                    1 if p["isSlotCompliant"] else 0,
                    p["slotAttendanceRate"],
                    p["paidAmount"],
                    p["attendanceRate"],
                ),
                reverse=True,
            )
            for p in plist:
                p["futureOccupancyShare"] = (
                    round((p.get("futureBookings", 0) / future_capacity) * 100, 1) if future_capacity > 0 else 0
                )
                # colour by per-slot reliability
                p["prediction"] = (
                    "likely" if p["isSlotCompliant"]
                    else ("uncertain" if p["slotAttendanceRate"] >= 50 else "unlikely")
                )
                p["isCompliance"] = False
                # Each patient's share of the slot occupancy: their bookings out of
                # the total available consultant-slots. The shares sum to slot_occ.
                p["occupancyShare"] = (
                    round((p["bookings"] / capacity) * 100, 1) if capacity > 0 else 0
                )
                # Their share of the booked portion (contribution to the total 100%)
                p["shareOfSlot"] = (
                    round((p["bookings"] / total_bookings) * 100) if total_bookings > 0 else 0
                )
            top_customer = None
            if plist:
                plist[0]["isCompliance"] = True
                best = plist[0]
                top_customer = {
                    "patientId": best.get("patientId", ""),
                    "patientName": best["patientName"],
                    "consultantName": best["consultantName"],
                    "attendanceRate": best["attendanceRate"],
                    "paidCount": best["paidCount"],
                    "cancelledCount": best["cancelledCount"],
                    "paidAmount": best["paidAmount"],
                    "slotTotal": best["slotTotal"],
                    "slotAttended": best["slotAttended"],
                    "slotAttendanceRate": best["slotAttendanceRate"],
                    "bookings": best["bookings"],
                    "prediction": best["prediction"],
                    # compliant for THIS slot = attended all their bookings here
                    "isCompliant": best["isSlotCompliant"],
                }
            cust_cells[day_str] = {
                "patients": plist,
                "count": sum(1 for p in plist if p["bookings"] > 0),  # distinct PAST customers
                "totalBookings": total_bookings,     # past bookings (= past numerator)
                "numerator": total_bookings,
                "denominator": capacity,
                "occupancyPct": slot_occ,
                "futureOccupancyPct": future_slot_occ,
                "futureNumerator": future_bookings,
                "futureDenominator": future_capacity,
                "futureCount": sum(1 for p in plist if p.get("futureBookings", 0) > 0),
                "topCustomer": top_customer,
                "scheduled": total_count > 0,   # scheduled but 0 patients => OPEN slot
                "freeConsultants": free_count,  # how many consultants are free to book
            }

        # Keep a row if it has a booking. When a single consultant is selected,
        # also keep rows where they're available (so their free slots show as Open).
        # Default view: keep a row only if it has a real booking somewhere.
        # When a single consultant is selected: keep ALL slot rows (the full ladder)
        # so every timing stays visible, with their free slots shown as Open.
        row_has_booking = any(cell["count"] > 0 or cell["futureNumerator"] > 0 for cell in cust_cells.values())
        keep_row = row_has_booking or bool(consultant_id)
        if not keep_row:
            continue

        schedule.append({"time": time_key, "display": display, "cells": cust_cells})
        consultant_schedule.append({"time": time_key, "display": display, "cells": cons_cells})

    week_label = f"Typical week · last {window} days"

    return {
        "week": {"label": week_label, "days": days, "offset": week_offset},
        "schedule": schedule,
        "consultantSchedule": consultant_schedule,
        "totalSlots": len(schedule),
        "window": window,
        "occurrences": occurrences,
    }


def get_consultant_info(consultant_id, center_id=None, window=14):
    """
    Profile for a single consultant over the last `window` days:
    name, division/designation, total bookings, distinct patients,
    busiest slots, and the customers they see most.
    """
    db = get_db()

    try:
        oid = ObjectId(consultant_id)
    except Exception:
        return {"error": "invalid consultant id"}

    # basic profile + division
    meta = {"name": "Unknown", "designation": "", "division": ""}
    for c in get_consultants_with_division():
        if c["consultantId"] == consultant_id:
            meta = {"name": c["name"], "designation": c["designation"], "division": c["division"]}
            break

    now_ist = datetime.utcnow() + IST_OFFSET
    start_utc = (now_ist - timedelta(days=window)) - IST_OFFSET
    now_utc = now_ist - IST_OFFSET

    query = {
        "consultant": oid,
        "appointmentStartTime": {"$gte": start_utc, "$lt": now_utc},
    }
    if center_id:
        try:
            query["center"] = ObjectId(center_id)
        except Exception:
            pass

    appts = list(db.appointments.find(query, {
        "patient": 1, "appointmentStartTime": 1, "status": 1,
    }))

    active = [a for a in appts if a.get("status") == "PAID"]

    slot_counter = Counter()
    patient_counter = Counter()
    for a in active:
        start = a.get("appointmentStartTime")
        if not start:
            continue
        start_ist = start + IST_OFFSET
        slot_counter[_minutes_to_display(start_ist.hour * 60 + start_ist.minute)] += 1
        pid = str(a.get("patient", ""))
        if pid:
            patient_counter[pid] += 1

    # resolve ALL customer names (show full list, not just top 8)
    all_pids = [p for p, _ in patient_counter.most_common()]
    names = {}
    if all_pids:
        for i in range(0, len(all_pids), 500):
            chunk = [ObjectId(p) for p in all_pids[i:i+500] if len(p) == 24]
            for u in db.users.find({"_id": {"$in": chunk}}, {"profileData": 1}):
                pd = u.get("profileData", {})
                names[str(u["_id"])] = f"{pd.get('firstName', '')} {pd.get('lastName', '')}".strip() or "Unknown"

    return {
        "consultantId": consultant_id,
        "name": meta["name"],
        "designation": meta["designation"],
        "division": meta["division"],
        "window": window,
        "totalBookings": len(active),
        "distinctPatients": len(patient_counter),
        "busiestSlots": [{"slot": s, "count": n} for s, n in slot_counter.most_common(4)],
        "topCustomers": [
            {"patientId": p, "patientName": names.get(p, "Unknown"), "bookings": n}
            for p, n in patient_counter.most_common()
        ],
    }


def get_consultants_for_center(center_id=None, division=None):
    """
    Consultants that actually work at a given centre (and optionally division),
    so the dropdown only lists relevant people instead of everyone.

    "Works at this centre" = has an AVAILABILITY event scoped to that centre,
    OR has taken an appointment there in the last 90 days (covers roster gaps).
    """
    db = get_db()
    cwd = get_consultants_with_division()
    if division:
        cwd = [c for c in cwd if c["division"] == division]

    if not center_id:
        return sorted(cwd, key=lambda c: c["name"])

    try:
        center_oid = ObjectId(center_id)
    except Exception:
        return sorted(cwd, key=lambda c: c["name"])

    valid = {c["consultantId"] for c in cwd}

    # 1) consultants with availability records at this centre
    at_center = set()
    for hid in db.events.distinct("host", {
        "eventType": "AVAILABILITY", "isActive": True,
        "hostType": "USER", "center": center_oid,
    }):
        sid = str(hid)
        if sid in valid:
            at_center.add(sid)

    # 2) consultants who actually took appointments at this centre recently
    since = datetime.utcnow() - timedelta(days=90)
    for cid in db.appointments.distinct("consultant", {
        "center": center_oid,
        "appointmentStartTime": {"$gte": since},
    }):
        sid = str(cid)
        if sid in valid:
            at_center.add(sid)

    result = [c for c in cwd if c["consultantId"] in at_center]
    return sorted(result, key=lambda c: c["name"])
