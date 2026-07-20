from typing import Optional
from pymongo import MongoClient
from app.config import get_settings

_client: Optional[MongoClient] = None


def get_client() -> MongoClient:
    global _client
    if _client is None:
        settings = get_settings()
        _client = MongoClient(settings.mongodb_uri)
    return _client


def get_db():
    settings = get_settings()
    return get_client()[settings.database_name]


def close_client():
    global _client
    if _client:
        _client.close()
        _client = None


def ensure_indexes():
    """Create indexes for faster queries. Safe to call multiple times."""
    db = get_db()
    # Appointments: most queried collection
    db.appointments.create_index("patient")
    db.appointments.create_index("consultant")
    db.appointments.create_index("center")
    db.appointments.create_index("appointmentStartTime")
    db.appointments.create_index("createdAt")
    db.appointments.create_index([("patient", 1), ("appointmentStartTime", 1)])
    db.appointments.create_index([("consultant", 1), ("appointmentStartTime", 1)])
    # Events
    db.events.create_index([("eventType", 1), ("host", 1), ("isActive", 1)])
    # Users
    db.users.create_index("userType")
    # Preferred timing
    db.preferredTimingSlots.create_index([("user", 1), ("isActive", 1)])
