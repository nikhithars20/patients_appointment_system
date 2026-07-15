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
