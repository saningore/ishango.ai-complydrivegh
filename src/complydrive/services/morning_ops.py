"""Morning reminder run, daily counts, and the Monday yard note.

Each school is its own transaction. A failure is stored and the next school still runs.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.config import reference_today
from complydrive.db.models import ComplianceCensus, Driver, School, Vehicle
from complydrive.db.session import get_session_factory
from complydrive.domain.status import document_status
from complydrive.services.ops_runs import write_ops_run
from complydrive.services.reminders import dispatch_queued_reminders, plan_baseline_reminders
from complydrive.services.weekly_note import send_weekly_note


def _open_session() -> Session:
    return get_session_factory()()


def active_school_ids() -> list[str]:
    session = _open_session()
    try:
        return list(
            session.scalars(select(School.id).where(School.active.is_(True)).order_by(School.id)).all()
        )
    finally:
        session.close()


def _count_documents(session: Session, school_id: str, today: date) -> dict[str, int]:
    overdue = due = ok = 0

    def add(expiry: date | None) -> None:
        nonlocal overdue, due, ok
        if expiry is None:
            return
        status = document_status(expiry, today)
        if status == "OVERDUE":
            overdue += 1
        elif status == "DUE_SOON":
            due += 1
        else:
            ok += 1

    for driver in session.scalars(select(Driver).where(Driver.school_id == school_id)).all():
        add(driver.licence_expiry)
    for vehicle in session.scalars(select(Vehicle).where(Vehicle.school_id == school_id)).all():
        add(vehicle.roadworthy_expiry)
        add(vehicle.insurance_expiry)
    return {"overdue_count": overdue, "due_soon_count": due, "ok_count": ok}


def record_census(session: Session, school_id: str, today: date) -> dict[str, int]:
    counts = _count_documents(session, school_id, today)
    row = session.scalar(
        select(ComplianceCensus).where(
            ComplianceCensus.school_id == school_id,
            ComplianceCensus.observed_on == today,
        )
    )
    if row is None:
        session.add(
            ComplianceCensus(
                school_id=school_id,
                observed_on=today,
                overdue_count=counts["overdue_count"],
                due_soon_count=counts["due_soon_count"],
                ok_count=counts["ok_count"],
            )
        )
    else:
        row.overdue_count = counts["overdue_count"]
        row.due_soon_count = counts["due_soon_count"]
        row.ok_count = counts["ok_count"]
    session.flush()
    return counts


def run_school_morning(school_id: str, today: date | None = None) -> dict:
    today = today or reference_today()
    session = _open_session()
    try:
        queued = plan_baseline_reminders(session, school_id, today=today)
        sent = dispatch_queued_reminders(session, school_id, today=today)
        counts = record_census(session, school_id, today)
        detail = (
            f"Queued {len(queued)} reminder(s), sent {sent}. "
            f"Overdue {counts['overdue_count']}, due soon {counts['due_soon_count']}, "
            f"current {counts['ok_count']}."
        )
        write_ops_run(
            session,
            school_id=school_id,
            flow_name="morning",
            ran_on=today,
            status="success",
            detail=detail,
        )
        session.commit()
        return {"school_id": school_id, "status": "success", "detail": detail, "sent": sent}
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def record_school_failure(school_id: str, today: date, exc: BaseException, flow_name: str = "morning") -> dict:
    detail = f"{exc.__class__.__name__}: {exc}"
    session = _open_session()
    try:
        write_ops_run(
            session,
            school_id=school_id,
            flow_name=flow_name,
            ran_on=today,
            status="failed",
            detail=detail,
        )
        session.commit()
    finally:
        session.close()
    return {"school_id": school_id, "status": "failed", "detail": detail[:500]}


def _summarize(results: list[dict]) -> dict:
    failed = [row for row in results if row.get("status") == "failed"]
    return {
        "schools": len(results),
        "failed": len(failed),
        "results": results,
    }


def run_morning_all(today: date | None = None) -> dict:
    today = today or reference_today()
    results: list[dict] = []
    for school_id in active_school_ids():
        try:
            results.append(run_school_morning(school_id, today))
        except Exception as exc:
            try:
                results.append(record_school_failure(school_id, today, exc))
            except Exception:
                results.append({"school_id": school_id, "status": "failed", "detail": str(exc)[:500]})
    return _summarize(results)


def run_school_monday_note(school_id: str, today: date | None = None) -> dict:
    today = today or reference_today()
    session = _open_session()
    try:
        sent = send_weekly_note(session, school_id, today)
        detail = (
            f"Monday note queued. Email {sent['sent']['email']}, WhatsApp {sent['sent']['whatsapp']}."
        )
        write_ops_run(
            session,
            school_id=school_id,
            flow_name="monday_note",
            ran_on=today,
            status="success",
            detail=detail,
        )
        session.commit()
        return {"school_id": school_id, "status": "success", "detail": detail}
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def run_monday_notes(today: date | None = None) -> dict:
    today = today or reference_today()
    if today.weekday() != 0:
        return {"skipped": True, "status": "skipped", "schools": 0, "failed": 0, "results": []}
    results: list[dict] = []
    for school_id in active_school_ids():
        try:
            results.append(run_school_monday_note(school_id, today))
        except Exception as exc:
            try:
                results.append(record_school_failure(school_id, today, exc, flow_name="monday_note"))
            except Exception:
                results.append({"school_id": school_id, "status": "failed", "detail": str(exc)[:500]})
    summary = _summarize(results)
    summary["skipped"] = False
    summary["status"] = "failed" if summary["failed"] else "success"
    return summary
