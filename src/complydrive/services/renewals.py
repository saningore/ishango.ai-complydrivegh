from __future__ import annotations

from datetime import date, timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.db.models import Driver, RenewalEvent, Vehicle
from complydrive.domain.status import validate_renewal_dates
from complydrive.services.audit import log_event


def record_renewal(
    session: Session,
    *,
    school_id: str,
    entity_type: str,
    entity_id: str,
    doc_type: str,
    new_expiry: date,
    renewed_on: date | None = None,
    actor: str = "admin",
) -> dict:
    """
    Record a completed renewal: append RenewalEvent and update live expiry on driver/vehicle.
    """
    renewed_on = renewed_on or date.today()
    doc_type = doc_type.upper()
    entity_type = entity_type.lower()

    if entity_type == "driver":
        driver = session.scalar(
            select(Driver).where(Driver.school_id == school_id, Driver.driver_id == entity_id)
        )
        if not driver:
            raise KeyError(f"Driver not found: {entity_id}")
        if doc_type != "LICENCE":
            raise ValueError("Driver renewals only support LICENCE")
        old_expiry = driver.licence_expiry
        warnings = validate_renewal_dates(
            old_expiry=old_expiry,
            new_expiry=new_expiry,
            renewed_on=renewed_on,
            today=renewed_on,
        )
        days_before = (old_expiry - renewed_on).days
        was_late = days_before < 0
        driver.licence_expiry = new_expiry
    elif entity_type == "vehicle":
        vehicle = session.scalar(
            select(Vehicle).where(Vehicle.school_id == school_id, Vehicle.vehicle_id == entity_id)
        )
        if not vehicle:
            raise KeyError(f"Vehicle not found: {entity_id}")
        if doc_type == "ROADWORTHY":
            old_expiry = vehicle.roadworthy_expiry
            vehicle.roadworthy_expiry = new_expiry
        elif doc_type == "INSURANCE":
            old_expiry = vehicle.insurance_expiry
            vehicle.insurance_expiry = new_expiry
        else:
            raise ValueError("Vehicle renewals support ROADWORTHY or INSURANCE")
        warnings = validate_renewal_dates(
            old_expiry=old_expiry,
            new_expiry=new_expiry,
            renewed_on=renewed_on,
            today=renewed_on,
        )
        days_before = (old_expiry - renewed_on).days
        was_late = days_before < 0
    else:
        raise ValueError("entity_type must be driver or vehicle")

    renewal_id = f"ren-{uuid4().hex[:10]}"
    event = RenewalEvent(
        school_id=school_id,
        renewal_id=renewal_id,
        driver_id=entity_id if entity_type == "driver" else f"veh:{entity_id}",
        doc_type=doc_type,
        renewed_on=renewed_on,
        expiry_at_renewal=new_expiry,
        days_before_expiry=days_before,
        was_late=was_late,
        reminders_sent=0,
    )
    session.add(event)
    from complydrive.ml.snapshots import label_snapshots

    label_snapshots(
        session,
        school_id=school_id,
        entity_id=entity_id,
        doc_type=doc_type,
        was_late=was_late,
        renewed_on=renewed_on,
    )
    log_event(
        session,
        school_id=school_id,
        action="record_renewal",
        actor=actor,
        entity_type=entity_type,
        entity_id=entity_id,
        detail=f"{doc_type} renewed → {new_expiry.isoformat()} (was_late={was_late})",
    )
    session.flush()
    return {
        "renewal_id": renewal_id,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "doc_type": doc_type,
        "old_expiry": old_expiry.isoformat(),
        "new_expiry": new_expiry.isoformat(),
        "was_late": was_late,
        "days_before_expiry": days_before,
        "warnings": warnings,
    }


def default_new_expiry(renewed_on: date, years: int = 1) -> date:
    try:
        return renewed_on.replace(year=renewed_on.year + years)
    except ValueError:
        # Feb 29 edge case
        return renewed_on + timedelta(days=365 * years)
