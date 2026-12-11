"""Pasted Traffitech or roadside notices. An open notice holds the car."""

from __future__ import annotations

import re
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.db.models import EnforcementNotice, Vehicle


def _norm(plate: str) -> str:
    return "".join(ch for ch in (plate or "").upper() if ch.isalnum())


def _find_date(text: str) -> date | None:
    iso = re.search(r"\b(20\d{2})-(\d{2})-(\d{2})\b", text)
    if iso:
        return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
    slash = re.search(r"\b(\d{1,2})/(\d{1,2})/(20\d{2})\b", text)
    if slash:
        return date(int(slash.group(3)), int(slash.group(2)), int(slash.group(1)))
    return None


def _match_vehicle(session: Session, school_id: str, text: str) -> tuple[str, str]:
    vehicles = list(session.scalars(select(Vehicle).where(Vehicle.school_id == school_id)).all())
    compact = _norm(text)
    for vehicle in vehicles:
        plate = _norm(vehicle.plate_number)
        if plate and plate in compact:
            return vehicle.vehicle_id, vehicle.plate_number
    loose = re.search(r"\b([A-Z]{2}[-\s]?\d{2,4}[-\s]?\d{2})\b", text.upper())
    plate = loose.group(1) if loose else ""
    return "", plate


def record_notice(session: Session, *, school_id: str, raw_text: str, today: date) -> EnforcementNotice:
    text = raw_text.strip()
    if len(text) < 8:
        raise ValueError("Paste the notice text, including the plate and the date if you have them")
    received = _find_date(text) or today
    vehicle_id, plate = _match_vehicle(session, school_id, text)
    row = EnforcementNotice(
        school_id=school_id,
        vehicle_id=vehicle_id,
        plate=plate,
        raw_text=text,
        received_on=received,
        pay_by=received + timedelta(days=14),
        status="open",
    )
    session.add(row)
    session.flush()
    return row


def list_notices(session: Session, school_id: str) -> list[EnforcementNotice]:
    return list(
        session.scalars(
            select(EnforcementNotice)
            .where(EnforcementNotice.school_id == school_id)
            .order_by(EnforcementNotice.pay_by)
        ).all()
    )


def clear_notice(session: Session, *, school_id: str, notice_id: int) -> EnforcementNotice:
    row = session.get(EnforcementNotice, notice_id)
    if row is None or row.school_id != school_id:
        raise KeyError("Notice not found")
    row.status = "cleared"
    session.flush()
    return row


def notice_public(row: EnforcementNotice, today: date) -> dict:
    overdue_days = max(0, (today - row.pay_by).days) if row.status == "open" else 0
    return {
        "id": row.id,
        "vehicle_id": row.vehicle_id,
        "plate": row.plate,
        "received_on": row.received_on.isoformat(),
        "pay_by": row.pay_by.isoformat(),
        "status": row.status,
        "days_past_deadline": overdue_days,
        "note": (
            "Pay within 14 days of the notice. After that, Traffitech adds 1% of the original "
            "fine each day. The amount on the SMS is the amount to pay. This screen does not invent a new fine."
        ),
        "raw_text": row.raw_text,
    }
