from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.database import close_client, ensure_indexes
from app.services.patient_service import (
    get_all_patients_ranked,
    get_patient_detail,
    get_patients_paginated,
    invalidate_cache,
    list_active_centers,
)
from app.services.booking_service import (
    get_consultants,
    get_available_slots,
)
from app.services.calendar_service import (
    get_centers,
    get_weekly_calendar,
)
from app.services.schedule_service import (
    get_all_centers as get_all_centers_list,
    get_schedule,
)
from app.services.occupancy_service import (
    get_occupancy,
    get_patient_attendance_pattern,
    get_slot_details,
)
from app.services.availability_service import (
    get_availability_grid,
    get_consultants_with_division,
    get_consultant_info,
    get_consultants_for_center,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Create indexes + pre-warm cache on startup
    import threading
    def warm():
        try:
            ensure_indexes()
            get_all_patients_ranked(limit=1)
            get_weekly_calendar()
        except Exception:
            pass
    threading.Thread(target=warm, daemon=True).start()
    yield
    close_client()


app = FastAPI(
    title="Stance Health - Priority Patients API",
    description="Enterprise API for analyzing patient appointment patterns across all patients.",
    version="2.0.0",
    lifespan=lifespan,
)

# CORS - allow all origins for development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def health_check():
    return {"status": "ok", "service": "stance-health-priority-patients", "version": "2.0.0"}


@app.get("/api/patients")
def patients_paginated(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500, alias="pageSize"),
    search: str = Query(default=""),
    sort_by: str = Query(default="rank", alias="sortBy"),
    sort_dir: str = Query(default="asc", alias="sortDir"),
    min_appointments: int = Query(default=0, ge=0, alias="minAppointments"),
    center_id: str = Query(default="", alias="centerId"),
):
    """
    Enterprise endpoint: paginated, searchable, sortable list of ALL patients.
    Supports server-side pagination, search by name/email/phone, sorting, filtering,
    and optional scoping to a single centre via centerId.
    """
    try:
        return get_patients_paginated(
            page=page,
            page_size=page_size,
            search=search,
            sort_by=sort_by,
            sort_dir=sort_dir,
            min_appointments=min_appointments,
            center_id=center_id,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/dashboard-centers")
def dashboard_centers():
    """Active centres for the dashboard centre dropdown."""
    try:
        return {"centers": list_active_centers()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/priority-patients")
def priority_patients(limit: int = Query(default=20, ge=1, le=500)):
    """
    Legacy endpoint: Get top N patients ranked by appointment count.
    """
    try:
        data = get_all_patients_ranked(limit=limit)
        return data
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/patients/{patient_id}")
def patient_detail(patient_id: str):
    """
    Get detailed appointment breakdown for a specific patient.
    """
    data = get_patient_detail(patient_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    return data


@app.post("/api/cache/refresh")
def refresh_cache():
    """Force refresh the patient data cache."""
    invalidate_cache()
    return {"status": "ok", "message": "Cache invalidated. Next request will rebuild."}


@app.get("/api/consultants")
def list_consultants(
    center_id: str = Query(default="", alias="centerId"),
    division: str = Query(default=""),
):
    """
    Active consultants. If centerId (and/or division) is given, only return the
    consultants who actually work at that centre so dropdowns stay short.
    """
    try:
        if center_id or division:
            return {"consultants": get_consultants_for_center(
                center_id=center_id or None,
                division=division or None,
            )}
        return {"consultants": get_consultants()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/booking/slots/{consultant_id}")
def booking_slots(
    consultant_id: str,
    patient_id: str = Query(default="", alias="patientId"),
):
    """
    Get available booking slots for a consultant.
    If patientId is provided, the first suggestion will be the patient's preferred time.
    Returns 4 suggested slots + full list of free slots.
    """
    try:
        data = get_available_slots(
            consultant_id=consultant_id,
            patient_id=patient_id if patient_id else None,
        )
        return data
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/centers")
def list_centers():
    """Get all active centers."""
    try:
        return {"centers": get_centers()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/calendar/weekly")
def weekly_calendar(
    week_offset: int = Query(default=0, alias="weekOffset"),
    center_id: str = Query(default="", alias="centerId"),
    consultant_id: str = Query(default="", alias="consultantId"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100, alias="pageSize"),
):
    """
    Calendar view with overlap detection and surge pricing.
    Paginated by date (pageSize = number of days per page).
    Overlaps computed across the FULL DB timeline.
    """
    try:
        data = get_weekly_calendar(
            week_offset=week_offset,
            center_id=center_id if center_id else None,
            consultant_id=consultant_id if consultant_id else None,
            page=page,
            page_size=page_size,
        )
        return data
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/schedule")
def schedule_view(
    consultant_id: str = Query(default="", alias="consultantId"),
    center_id: str = Query(default="", alias="centerId"),
    week_offset: int = Query(default=0, alias="weekOffset"),
):
    """
    Front desk schedule view: time slots × days grid.
    Shows who booked each slot and predicts attendance from 14-day history.
    """
    try:
        return get_schedule(
            consultant_id=consultant_id if consultant_id else None,
            center_id=center_id if center_id else None,
            week_offset=week_offset,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/all-centers")
def all_centers():
    """Get ALL centers (not filtered)."""
    try:
        return {"centers": get_all_centers_list()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/occupancy")
def occupancy_view(
    center_id: str = Query(default="", alias="centerId"),
    consultant_id: str = Query(default="", alias="consultantId"),
):
    """
    Occupancy % per time slot per day (Mon-Sat).
    Based on past 14 days of booking data.
    """
    try:
        return get_occupancy(
            center_id=center_id if center_id else None,
            consultant_id=consultant_id if consultant_id else None,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/patients/{patient_id}/pattern")
def patient_pattern(patient_id: str):
    """
    Patient's attendance heatmap: Mon-Sat × time slots with attendance %.
    """
    try:
        return get_patient_attendance_pattern(patient_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/slot-details")
def slot_detail(
    day: str = Query(..., alias="day"),
    time: str = Query(..., alias="time"),
    center_id: str = Query(default="", alias="centerId"),
    consultant_id: str = Query(default="", alias="consultantId"),
):
    """Get patient names, compliance, attendance % for a specific day+time slot."""
    try:
        return get_slot_details(
            day_name=day,
            time_slot=time,
            center_id=center_id if center_id else None,
            consultant_id=consultant_id if consultant_id else None,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/availability")
def availability_grid(
    date: str = Query(...),
    center_id: str = Query(default="", alias="centerId"),
    division: str = Query(default=""),
    window: int = Query(default=14, ge=7, le=60),
):
    """
    Consultant availability grid for a specific date.
    Shows who's free, occupancy %, and ranked recommendations.
    Toggle: division='physio' or 'snc'
    Window: 14/30/60 days for occupancy calculation
    """
    try:
        return get_availability_grid(
            date_str=date,
            center_id=center_id if center_id else None,
            division=division if division else None,
            window=window,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/consultants/{consultant_id}/info")
def consultant_info(
    consultant_id: str,
    center_id: str = Query(default="", alias="centerId"),
    window: int = Query(default=14, ge=7, le=60),
):
    """Profile + recent booking stats for a single consultant."""
    try:
        return get_consultant_info(
            consultant_id,
            center_id=center_id if center_id else None,
            window=window,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/consultants-divisions")
def consultants_with_divisions():
    """Get all consultants with their division (Physio/SNC)."""
    try:
        return {"consultants": get_consultants_with_division()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/weekly-grid")
def weekly_grid(
    consultant_id: str = Query(default="", alias="consultantId"),
    center_id: str = Query(default="", alias="centerId"),
    division: str = Query(default=""),
    week_offset: int = Query(default=0, alias="weekOffset"),
    window: int = Query(default=14, ge=7, le=60),
):
    """Weekly grid: Time (Y) × Mon-Sat (X) with patient names."""
    try:
        from app.services.availability_service import get_weekly_grid
        return get_weekly_grid(
            consultant_id=consultant_id if consultant_id else None,
            center_id=center_id if center_id else None,
            division=division if division else None,
            week_offset=week_offset,
            window=window,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
