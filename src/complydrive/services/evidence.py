"""A photo of a renewed sticker or licence moves the expiry the yard reads."""

from __future__ import annotations

import re
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.config import DATA_DIR
from complydrive.db.models import ClearanceEvidence, Driver, Vehicle
from complydrive.utils.time import utc_now

_DOC_TYPES = {"LICENCE": "driver", "ROADWORTHY": "vehicle", "INSURANCE": "vehicle"}
_MAX_BYTES = 5_000_000


def record_clearance(
    session: Session,
    *,
    school_id: str,
    entity_type: str,
    entity_id: str,
    doc_type: str,
    new_expiry: date,
    today: date,
    note: str,
    filename: str,
    content: bytes,
) -> ClearanceEvidence:
    kind = doc_type.strip().upper()
    expected = _DOC_TYPES.get(kind)
    if expected is None or entity_type != expected:
        raise ValueError("Use LICENCE for an instructor, or ROADWORTHY or INSURANCE for a car")
    if new_expiry <= today:
        raise ValueError("The new expiry has to be after today, or the yard hold stays")
    if len(content) < 32 or len(content) > _MAX_BYTES:
        raise ValueError("Attach a photo of the new document")
    if kind == "LICENCE":
        driver = session.scalar(
            select(Driver).where(Driver.school_id == school_id, Driver.driver_id == entity_id)
        )
        if driver is None:
            raise KeyError(f"Driver not found: {entity_id}")
        driver.licence_expiry = new_expiry
    else:
        vehicle = session.scalar(
            select(Vehicle).where(Vehicle.school_id == school_id, Vehicle.vehicle_id == entity_id)
        )
        if vehicle is None:
            raise KeyError(f"Vehicle not found: {entity_id}")
        if kind == "ROADWORTHY":
            vehicle.roadworthy_expiry = new_expiry
        else:
            vehicle.insurance_expiry = new_expiry
    safe = re.sub(r"[^a-zA-Z0-9.]+", "-", filename or "document")[:60]
    folder = DATA_DIR / "evidence" / school_id
    folder.mkdir(parents=True, exist_ok=True)
    stamp = utc_now().strftime("%Y%m%d%H%M%S%f")
    path = folder / f"{stamp}-{safe}"
    path.write_bytes(content)
    row = ClearanceEvidence(
        school_id=school_id,
        entity_type=entity_type,
        entity_id=entity_id,
        doc_type=kind,
        new_expiry=new_expiry,
        note=note.strip(),
        filename=path.name,
    )
    session.add(row)
    session.flush()
    return row
