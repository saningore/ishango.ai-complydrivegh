"""Record and read Prefect job results. The school page shows the last success."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.db.models import ComplianceCensus, OpsRun
from complydrive.utils.time import utc_now

PLATFORM_SCHOOL = ""


def write_ops_run(
    session: Session,
    *,
    school_id: str,
    flow_name: str,
    ran_on: date,
    status: str,
    detail: str,
    finished_at: datetime | None = None,
) -> OpsRun:
    row = OpsRun(
        school_id=school_id,
        flow_name=flow_name,
        ran_on=ran_on,
        status=status,
        detail=(detail or "")[:500],
        finished_at=finished_at or utc_now(),
    )
    session.add(row)
    session.flush()
    return row


def latest_run(session: Session, school_id: str, flow_name: str) -> OpsRun | None:
    return session.scalar(
        select(OpsRun)
        .where(OpsRun.school_id == school_id, OpsRun.flow_name == flow_name)
        .order_by(OpsRun.finished_at.desc(), OpsRun.id.desc())
        .limit(1)
    )


def latest_success(session: Session, school_id: str, flow_name: str) -> OpsRun | None:
    return session.scalar(
        select(OpsRun)
        .where(
            OpsRun.school_id == school_id,
            OpsRun.flow_name == flow_name,
            OpsRun.status == "success",
        )
        .order_by(OpsRun.finished_at.desc(), OpsRun.id.desc())
        .limit(1)
    )


def _public_run(row: OpsRun | None) -> dict | None:
    if row is None:
        return None
    return {
        "status": row.status,
        "detail": row.detail,
        "ran_on": row.ran_on.isoformat(),
        "finished_at": row.finished_at.isoformat() if row.finished_at else None,
    }


def school_ops_status(session: Session, school_id: str, today: date) -> dict:
    morning = latest_run(session, school_id, "morning")
    success = latest_success(session, school_id, "morning")
    census = session.scalar(
        select(ComplianceCensus).where(
            ComplianceCensus.school_id == school_id,
            ComplianceCensus.observed_on == today,
        )
    )
    return {
        "flow": "morning",
        "latest_status": morning.status if morning else "never",
        "latest_detail": morning.detail if morning else "",
        "latest_finished_at": morning.finished_at.isoformat() if morning and morning.finished_at else None,
        "last_success_at": success.finished_at.isoformat() if success and success.finished_at else None,
        "census": None
        if census is None
        else {
            "observed_on": census.observed_on.isoformat(),
            "overdue_count": census.overdue_count,
            "due_soon_count": census.due_soon_count,
            "ok_count": census.ok_count,
        },
        "source_watch": _public_run(latest_run(session, PLATFORM_SCHOOL, "source_watch")),
        "monday_note": _public_run(latest_run(session, school_id, "monday_note")),
    }
