from __future__ import annotations

import hashlib
import hmac
import secrets

from sqlalchemy.orm import Session

from complydrive.config import API_KEY, AUTH_DISABLED
from complydrive.db.models import School


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def generate_api_key() -> str:
    return f"cd_{secrets.token_urlsafe(24)}"


def set_school_api_key(session: Session, school_id: str, raw_key: str | None = None) -> str:
    school = session.get(School, school_id)
    if not school:
        raise ValueError(f"Unknown school: {school_id}")
    key = raw_key or generate_api_key()
    school.api_key_hash = hash_api_key(key)
    session.flush()
    return key


def verify_request_api_key(session: Session, school_id: str, provided: str | None) -> bool:
    """Auth is off by default for local/demo; enable by COMPLYDRIVE_AUTH_DISABLED=0."""
    if AUTH_DISABLED and not API_KEY:
        return True
    if not provided:
        return False
    if API_KEY and hmac.compare_digest(provided, API_KEY):
        return True
    school = session.get(School, school_id)
    if not school or not school.api_key_hash:
        return bool(API_KEY and hmac.compare_digest(provided, API_KEY))
    return hmac.compare_digest(school.api_key_hash, hash_api_key(provided))
