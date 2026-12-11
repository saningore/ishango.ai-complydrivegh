"""Record what was known on the morning a reminder decision was made."""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from complydrive.config import BASELINE_NAME
from complydrive.db.models import DecisionSnapshot, Driver, Reminder, RenewalEvent, Vehicle


def _prior_lates(session: Session, school_id: str, renewal_driver_id: str, today: date) -> int:
    return int(
        session.scalar(
            select(func.count())
            .select_from(RenewalEvent)
            .where(
                RenewalEvent.school_id == school_id,
                RenewalEvent.driver_id == renewal_driver_id,
                RenewalEvent.was_late.is_(True),
                RenewalEvent.renewed_on < today,
            )
        )
        or 0
    )


def _reminders_sent(session: Session, school_id: str, entity_id: str, doc_type: str, today: date) -> int:
    return int(
        session.scalar(
            select(func.count())
            .select_from(Reminder)
            .where(
                Reminder.school_id == school_id,
                Reminder.entity_id == entity_id,
                Reminder.doc_type == doc_type,
                Reminder.scheduled_for <= today,
            )
        )
        or 0
    )


def _upsert(
    session: Session,
    *,
    school_id: str,
    entity_type: str,
    entity_id: str,
    doc_type: str,
    today: date,
    days: int,
    prior_key: str,
) -> None:
    existing = session.scalar(
        select(DecisionSnapshot).where(
            DecisionSnapshot.school_id == school_id,
            DecisionSnapshot.entity_type == entity_type,
            DecisionSnapshot.entity_id == entity_id,
            DecisionSnapshot.doc_type == doc_type,
            DecisionSnapshot.decided_on == today,
        )
    )
    prior = _prior_lates(session, school_id, prior_key, today)
    sent = _reminders_sent(session, school_id, entity_id, doc_type, today)
    if existing:
        if existing.outcome_was_late is None:
            existing.days_until_expiry = days
            existing.prior_late_count = prior
            existing.reminders_sent = sent
            existing.policy = BASELINE_NAME
        return
    session.add(
        DecisionSnapshot(
            school_id=school_id,
            entity_type=entity_type,
            entity_id=entity_id,
            doc_type=doc_type,
            decided_on=today,
            days_until_expiry=days,
            prior_late_count=prior,
            reminders_sent=sent,
            policy=BASELINE_NAME,
        )
    )


def record_open_snapshots(session: Session, school_id: str, today: date) -> int:
    """One row per open document for this school and day."""
    before = session.scalar(
        select(func.count()).select_from(DecisionSnapshot).where(DecisionSnapshot.school_id == school_id)
    ) or 0
    for driver in session.scalars(select(Driver).where(Driver.school_id == school_id)).all():
        days = (driver.licence_expiry - today).days
        _upsert(
            session,
            school_id=school_id,
            entity_type="driver",
            entity_id=driver.driver_id,
            doc_type="LICENCE",
            today=today,
            days=days,
            prior_key=driver.driver_id,
        )
    for vehicle in session.scalars(select(Vehicle).where(Vehicle.school_id == school_id)).all():
        for doc_type, expiry in (
            ("ROADWORTHY", vehicle.roadworthy_expiry),
            ("INSURANCE", vehicle.insurance_expiry),
        ):
            _upsert(
                session,
                school_id=school_id,
                entity_type="vehicle",
                entity_id=vehicle.vehicle_id,
                doc_type=doc_type,
                today=today,
                days=(expiry - today).days,
                prior_key=f"veh:{vehicle.vehicle_id}",
            )
    session.flush()
    after = session.scalar(
        select(func.count()).select_from(DecisionSnapshot).where(DecisionSnapshot.school_id == school_id)
    ) or 0
    return int(after - before)


def label_snapshots(
    session: Session,
    *,
    school_id: str,
    entity_id: str,
    doc_type: str,
    was_late: bool,
    renewed_on: date,
) -> int:
    """Fill outcomes on snapshots taken before this renewal."""
    rows = list(
        session.scalars(
            select(DecisionSnapshot).where(
                DecisionSnapshot.school_id == school_id,
                DecisionSnapshot.entity_id == entity_id,
                DecisionSnapshot.doc_type == doc_type,
                DecisionSnapshot.decided_on <= renewed_on,
                DecisionSnapshot.outcome_was_late.is_(None),
            )
        ).all()
    )
    for row in rows:
        row.outcome_was_late = was_late
        row.outcome_on = renewed_on
    session.flush()
    return len(rows)
