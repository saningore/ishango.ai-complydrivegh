from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.config import REMINDER_OFFSET_DAYS, reference_today
from complydrive.db.models import Driver, Reminder, Vehicle
from complydrive.domain.status import days_until_expiry


def baseline_should_remind(
    expiry: str | date,
    today: date,
    offsets: tuple[int, ...] = REMINDER_OFFSET_DAYS,
) -> bool:
    """True when days-until-expiry hits a baseline offset, needs catch-up, or is overdue."""
    exp = expiry if isinstance(expiry, str) else expiry.isoformat()
    days = days_until_expiry(exp, today)
    return bool(reminder_targets_for_days(days, offsets))


def reminder_targets_for_days(
    days: int,
    offsets: tuple[int, ...] = REMINDER_OFFSET_DAYS,
) -> list[int]:
    """
    Which reminder offsets should fire today for a document with `days` until expiry.

    - Overdue → [-1]
    - Exact offset hit (30/14/7) → that offset
    - Catch-up: if we missed the exact day (e.g. days=25 after missing day-30),
      fire the nearest passed offset so schools still get notified.
    """
    if days < 0:
        return [-1]
    if days in offsets:
        return [days]
    passed = [o for o in offsets if days < o]
    if not passed:
        return []
    # Nearest missed window (smallest offset still greater than days)
    nearest = min(passed)
    return [nearest]


def _recent_reminder_exists(
    session: Session,
    *,
    school_id: str,
    entity_id: str,
    doc_type: str,
    offset_days: int,
    today: date,
    lookback_days: int = 45,
) -> bool:
    """Avoid spamming the same offset every day after a catch-up fire."""
    since = today - timedelta(days=lookback_days)
    existing = session.scalar(
        select(Reminder).where(
            Reminder.school_id == school_id,
            Reminder.entity_id == entity_id,
            Reminder.doc_type == doc_type,
            Reminder.offset_days == offset_days,
            Reminder.scheduled_for >= since,
        ).limit(1)
    )
    return existing is not None


def _add_reminder(
    session: Session,
    *,
    school_id: str,
    entity_type: str,
    entity_id: str,
    doc_type: str,
    offset_days: int,
    today: date,
    message: str,
) -> Reminder | None:
    if _recent_reminder_exists(
        session,
        school_id=school_id,
        entity_id=entity_id,
        doc_type=doc_type,
        offset_days=offset_days,
        today=today,
        lookback_days=7 if offset_days < 0 else max(offset_days, 7),
    ):
        return None
    # Same-day exact duplicate guard
    existing = session.scalar(
        select(Reminder).where(
            Reminder.school_id == school_id,
            Reminder.entity_id == entity_id,
            Reminder.doc_type == doc_type,
            Reminder.offset_days == offset_days,
            Reminder.scheduled_for == today,
        )
    )
    if existing:
        return None
    rem = Reminder(
        school_id=school_id,
        entity_type=entity_type,
        entity_id=entity_id,
        doc_type=doc_type,
        channel="email+whatsapp+sms",
        offset_days=offset_days,
        scheduled_for=today,
        status="queued",
        message=message,
    )
    session.add(rem)
    return rem


def plan_baseline_reminders(
    session: Session,
    school_id: str,
    today: date | None = None,
    offsets: tuple[int, ...] = REMINDER_OFFSET_DAYS,
) -> list[Reminder]:
    """Baseline + catch-up: queue 30/14/7, missed windows, and overdue items for email and WhatsApp."""
    today = today or reference_today()
    created: list[Reminder] = []

    for driver in session.scalars(select(Driver).where(Driver.school_id == school_id)).all():
        days = (driver.licence_expiry - today).days
        for offset in reminder_targets_for_days(days, offsets):
            if days < 0:
                msg = (
                    f"[ComplyDrive] OVERDUE LICENCE for {driver.full_name} ({driver.driver_id}) — "
                    f"expired {driver.licence_expiry.isoformat()} ({abs(days)} day(s) late). "
                    f"Contact: {driver.phone}."
                )
            elif days == offset:
                msg = (
                    f"[ComplyDrive] LICENCE for {driver.full_name} ({driver.driver_id}) expires in "
                    f"{days} day(s) ({driver.licence_expiry.isoformat()}). Contact: {driver.phone}."
                )
            else:
                msg = (
                    f"[ComplyDrive] CATCH-UP: LICENCE for {driver.full_name} ({driver.driver_id}) "
                    f"is inside the {offset}-day window ({days} day(s) left, "
                    f"expires {driver.licence_expiry.isoformat()}). Contact: {driver.phone}."
                )
            rem = _add_reminder(
                session,
                school_id=school_id,
                entity_type="driver",
                entity_id=driver.driver_id,
                doc_type="LICENCE",
                offset_days=offset,
                today=today,
                message=msg,
            )
            if rem:
                created.append(rem)

    for vehicle in session.scalars(select(Vehicle).where(Vehicle.school_id == school_id)).all():
        for doc_type, expiry in (
            ("ROADWORTHY", vehicle.roadworthy_expiry),
            ("INSURANCE", vehicle.insurance_expiry),
        ):
            days = (expiry - today).days
            for offset in reminder_targets_for_days(days, offsets):
                if days < 0:
                    msg = (
                        f"[ComplyDrive] OVERDUE {doc_type} for {vehicle.plate_number} "
                        f"({vehicle.vehicle_id}) — expired {expiry.isoformat()} "
                        f"({abs(days)} day(s) late)."
                    )
                elif days == offset:
                    msg = (
                        f"[ComplyDrive] {doc_type} for {vehicle.plate_number} ({vehicle.vehicle_id}) "
                        f"expires in {days} day(s) ({expiry.isoformat()})."
                    )
                else:
                    msg = (
                        f"[ComplyDrive] CATCH-UP: {doc_type} for {vehicle.plate_number} "
                        f"({vehicle.vehicle_id}) is inside the {offset}-day window "
                        f"({days} day(s) left, expires {expiry.isoformat()})."
                    )
                rem = _add_reminder(
                    session,
                    school_id=school_id,
                    entity_type="vehicle",
                    entity_id=vehicle.vehicle_id,
                    doc_type=doc_type,
                    offset_days=offset,
                    today=today,
                    message=msg,
                )
                if rem:
                    created.append(rem)

    from complydrive.ml.snapshots import record_open_snapshots

    record_open_snapshots(session, school_id, today)
    session.flush()
    return created


def list_reminders(session: Session, school_id: str, status: str | None = None) -> list[Reminder]:
    stmt = select(Reminder).where(Reminder.school_id == school_id)
    if status:
        stmt = stmt.where(Reminder.status == status)
    return list(session.scalars(stmt.order_by(Reminder.scheduled_for.desc())).all())


def dispatch_queued_reminders(session: Session, school_id: str, today: date | None = None) -> int:
    """Turn queued reminders into email, WhatsApp links, and SMS."""
    from complydrive.services.messaging import fanout_reminders
    from complydrive.services.yard import yard_gate

    today = today or reference_today()
    queued = list_reminders(session, school_id, status="queued")
    yard_text = yard_gate(session, school_id, today)["text"]
    fanout_reminders(session, school_id, queued, yard_text=yard_text, today=today)
    for rem in queued:
        rem.status = "sent"
        rem.channel = "email+whatsapp+sms"
    session.flush()
    return len(queued)
