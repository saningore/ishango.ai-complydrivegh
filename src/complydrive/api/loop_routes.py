"""Branches, offence history, refresher decisions, and the offline inbox."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from complydrive.api.deps import require_api_key
from complydrive.api.store_access import get_store
from complydrive.services.branches import list_branches
from complydrive.services.offences import (
    close_need,
    company_report,
    driver_report,
    list_offences,
    record_offence,
)
from complydrive.services.sync_inbox import INSPECTION_ITEMS, apply_events

router = APIRouter(tags=["compliance-loop"])


class OffenceBody(BaseModel):
    driver_id: str = Field(min_length=2)
    kind: str = "other"
    occurred_on: date
    source: str = "traffitech"
    vehicle_id: str = ""
    plate: str = ""
    ticket_number: str = ""
    amount_text: str = ""
    raw_text: str = ""
    branch_id: str = ""


class NeedBody(BaseModel):
    status: str


class SyncBody(BaseModel):
    device_id: str = "web"
    events: list[dict]


@router.get("/compliance/branches")
def get_branches(school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    rows = list_branches(store.session, store.school_id)
    return {
        "items": [{"branch_id": row.branch_id, "name": row.name} for row in rows],
    }


@router.get("/compliance/offences")
def get_offences(driver_id: str | None = None, school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    rows = list_offences(store.session, store.school_id, driver_id)
    return {
        "count": len(rows),
        "items": [
            {
                "id": row.id,
                "driver_id": row.driver_id,
                "kind": row.kind,
                "occurred_on": row.occurred_on.isoformat(),
                "ticket_number": row.ticket_number,
                "amount_text": row.amount_text,
                "plate": row.plate,
                "source": row.source,
            }
            for row in rows
        ],
    }


@router.post("/compliance/offences")
def post_offence(body: OffenceBody, school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    try:
        row = record_offence(
            store.session,
            school_id=store.school_id,
            driver_id=body.driver_id,
            kind=body.kind,
            occurred_on=body.occurred_on,
            source=body.source,
            vehicle_id=body.vehicle_id,
            plate=body.plate,
            ticket_number=body.ticket_number,
            amount_text=body.amount_text,
            raw_text=body.raw_text,
            branch_id=body.branch_id,
        )
        store.session.commit()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"id": row.id, "kind": row.kind, "driver_id": row.driver_id}


@router.get("/compliance/reports/company")
def get_company_report(school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    return company_report(store.session, store.school_id)


@router.get("/compliance/drivers/{driver_id}/report")
def get_driver_report(driver_id: str, school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    try:
        return driver_report(store.session, store.school_id, driver_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/compliance/refresher/{need_id}")
def post_need(need_id: int, body: NeedBody, school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    try:
        row = close_need(store.session, store.school_id, need_id, body.status)
        store.session.commit()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"id": row.id, "status": row.status, "topic": row.topic}


@router.post("/sync/events")
def post_sync(body: SyncBody, school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    result = apply_events(
        store.session,
        school_id=store.school_id,
        device_id=body.device_id,
        events=body.events,
    )
    store.session.commit()
    return result


@router.get("/compliance/inspection-items")
def get_inspection_items(school_id: str = Depends(require_api_key)) -> dict:
    return {"items": list(INSPECTION_ITEMS)}
