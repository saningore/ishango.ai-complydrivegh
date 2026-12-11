from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from complydrive.api.deps import require_module
from complydrive.api.store_access import get_store
from complydrive.services.identity import AuthContext
from complydrive.services.pilot import upcoming_calendar, pilot_board, week_buckets

router = APIRouter(tags=["pilot"])


@router.get("/compliance/pilot/board")
def get_pilot_board(auth: AuthContext = Depends(require_module("drivers"))) -> dict:
    """Primary pilot workflow: licences + vehicle docs + reminder actions."""
    return pilot_board(get_store(auth.school_id))


@router.get("/compliance/calendar")
def get_expiry_calendar(
    horizon_days: int = Query(90, ge=7, le=365),
    auth: AuthContext = Depends(require_module("drivers")),
) -> dict:
    return upcoming_calendar(get_store(auth.school_id), horizon_days=horizon_days)


@router.get("/compliance/calendar/weeks")
def get_calendar_weeks(auth: AuthContext = Depends(require_module("drivers"))) -> dict:
    return week_buckets(get_store(auth.school_id))
