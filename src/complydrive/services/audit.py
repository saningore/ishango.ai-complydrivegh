from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.db.models import AuditEvent


def log_event(
    session: Session,
    *,
    school_id: str,
    action: str,
    actor: str = "system",
    entity_type: str | None = None,
    entity_id: str | None = None,
    detail: str = "",
) -> AuditEvent:
    event = AuditEvent(
        school_id=school_id,
        actor=actor,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        detail=detail[:2000],
    )
    session.add(event)
    session.flush()
    return event


def list_audit_events(session: Session, school_id: str, limit: int = 50) -> list[AuditEvent]:
    return list(
        session.scalars(
            select(AuditEvent)
            .where(AuditEvent.school_id == school_id)
            .order_by(AuditEvent.created_at.desc())
            .limit(limit)
        ).all()
    )
