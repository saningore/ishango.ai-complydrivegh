"""Apply offline events once. A repeated event id does not create a second offence."""

from __future__ import annotations

import json
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.db.models import InspectionTick, SyncEvent
from complydrive.services.offences import record_offence

INSPECTION_ITEMS = ("tyres", "lights", "brakes", "mirrors", "seatbelts", "windscreen", "horn")


def apply_events(session: Session, *, school_id: str, device_id: str, events: list[dict]) -> dict:
    results = []
    for event in events:
        event_id = str(event.get("event_id", "")).strip()
        kind = str(event.get("kind", "")).strip()
        payload = event.get("payload") or {}
        if not event_id:
            results.append({"event_id": "", "status": "rejected", "detail": "Each event needs an id"})
            continue
        prior = session.scalar(select(SyncEvent).where(SyncEvent.event_id == event_id))
        if prior is not None:
            results.append({"event_id": event_id, "status": "duplicate", "detail": prior.detail})
            continue
        try:
            detail = _apply_one(session, school_id, kind, payload)
            status = "applied"
        except (KeyError, ValueError) as exc:
            detail = str(exc)
            status = "rejected"
        session.add(
            SyncEvent(
                event_id=event_id,
                school_id=school_id,
                device_id=device_id,
                kind=kind or "unknown",
                payload=json.dumps(payload)[:4000],
                status=status,
                detail=detail,
            )
        )
        results.append({"event_id": event_id, "status": status, "detail": detail})
    session.flush()
    return {
        "accepted": sum(1 for row in results if row["status"] == "applied"),
        "duplicate": sum(1 for row in results if row["status"] == "duplicate"),
        "rejected": sum(1 for row in results if row["status"] == "rejected"),
        "results": results,
    }


def _apply_one(session: Session, school_id: str, kind: str, payload: dict) -> str:
    if kind == "offence":
        occurred = date.fromisoformat(str(payload.get("occurred_on")))
        row = record_offence(
            session,
            school_id=school_id,
            driver_id=str(payload.get("driver_id", "")),
            kind=str(payload.get("kind", "other")),
            occurred_on=occurred,
            source=str(payload.get("source", "traffitech")),
            vehicle_id=str(payload.get("vehicle_id", "")),
            plate=str(payload.get("plate", "")),
            ticket_number=str(payload.get("ticket_number", "")),
            amount_text=str(payload.get("amount_text", "")),
            raw_text=str(payload.get("raw_text", "")),
            branch_id=str(payload.get("branch_id", "")),
        )
        return f"offence {row.id} {row.kind}"
    if kind == "inspection":
        vehicle_id = str(payload.get("vehicle_id", "")).strip()
        if not vehicle_id:
            raise ValueError("An inspection names a car")
        checked = date.fromisoformat(str(payload.get("checked_on")))
        ticks = payload.get("ticks") or []
        saved = 0
        for tick in ticks:
            item = str(tick.get("item", "")).strip().lower()
            if item not in INSPECTION_ITEMS:
                continue
            session.add(
                InspectionTick(
                    school_id=school_id,
                    vehicle_id=vehicle_id,
                    item=item,
                    ok=bool(tick.get("ok", True)),
                    note=str(tick.get("note", ""))[:500],
                    checked_on=checked,
                    event_id=str(payload.get("event_id", "")),
                )
            )
            saved += 1
        if saved == 0:
            raise ValueError("Tick at least one of tyres, lights, brakes, mirrors, seatbelts, windscreen, horn")
        session.flush()
        return f"inspection {vehicle_id} {saved}"
    raise ValueError(f"Unknown event kind: {kind}")
