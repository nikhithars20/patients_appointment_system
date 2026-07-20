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
)
from app.services.booking_service import (
    get_consultants,
    get_available_slots,
)
from app.services.calendar_service import (
    get_centers,
    get_weekly_calendar,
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
):
    """
    Enterprise endpoint: paginated, searchable, sortable list of ALL patients.
    Supports server-side pagination, search by name/email/phone, sorting, and filtering.
    """
    try:
        return get_patients_paginated(
            page=page,
            page_size=page_size,
            search=search,
            sort_by=sort_by,
            sort_dir=sort_dir,
            min_appointments=min_appointments,
        )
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
def list_consultants():
    """Get all active consultants."""
    try:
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
