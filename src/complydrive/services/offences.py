"""Offences attributed to a driver, and the refresher the company should decide on."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.db.models import Driver, RefresherNeed, RoadOffence

KINDS = (
    "speeding",
    "red_light",
    "seatbelt",
    "phone",
    "overtaking",
    "expired_licence",
    "expired_roadworthy",
    "uninsured",
    "siren",
    "other",
)

# Company rule, not a statute. The count is offences already recorded for that driver.
_TOPIC_AT = {
    "speeding": ("speed", 2),
    "red_light": ("junctions", 1),
    "seatbelt": ("seatbelt", 2),
    "phone": ("phone", 1),
    "overtaking": ("overtaking", 2),
    "expired_licence": ("documents", 1),
    "expired_roadworthy": ("documents", 1),
    "uninsured": ("documents", 1),
    "siren": ("siren", 1),
}


def guess_kind(text: str) -> str:
    lowered = (text or "").lower()
    pairs = (
        ("speed", "speeding"),
        ("red light", "red_light"),
        ("seatbelt", "seatbelt"),
        ("seat belt", "seatbelt"),
        ("phone", "phone"),
        ("overtak", "overtaking"),
        ("licence", "expired_licence"),
        ("license", "expired_licence"),
        ("roadworth", "expired_roadworthy"),
        ("insur", "uninsured"),
        ("siren", "siren"),
    )
    for needle, kind in pairs:
        if needle in lowered:
            return kind
    return "other"


def recommend(counts: dict[str, int]) -> list[dict]:
    needs = []
    seen_topics = set()
    for kind, (topic, threshold) in _TOPIC_AT.items():
        count = int(counts.get(kind, 0))
        if count < threshold or topic in seen_topics:
            continue
        seen_topics.add(topic)
        needs.append(
            {
                "topic": topic,
                "offence_count": count,
                "reason": (
                    f"{count} recorded {kind.replace('_', ' ')} offence(s). "
                    f"Company rule opens {topic} refresher at {threshold}."
                ),
            }
        )
    total = sum(int(value) for value in counts.values())
    if total >= 5:
        needs.append(
            {
                "topic": "stand_down",
                "offence_count": total,
                "reason": (
                    f"{total} offences on file. "
                    "The company decision is whether this driver keeps a car until retraining is done."
                ),
            }
        )
    elif total >= 3:
        needs.append(
            {
                "topic": "duty_review",
                "offence_count": total,
                "reason": f"{total} offences on file. Review this driver before the next week of lessons.",
            }
        )
    return needs


def record_offence(
    session: Session,
    *,
    school_id: str,
    driver_id: str,
    kind: str,
    occurred_on: date,
    source: str = "traffitech",
    vehicle_id: str = "",
    plate: str = "",
    ticket_number: str = "",
    amount_text: str = "",
    raw_text: str = "",
    branch_id: str = "",
) -> RoadOffence:
    driver = session.scalar(select(Driver).where(Driver.school_id == school_id, Driver.driver_id == driver_id))
    if driver is None:
        raise KeyError(f"Driver not found: {driver_id}")
    cleaned = kind if kind in KINDS else guess_kind(raw_text or kind)
    row = RoadOffence(
        school_id=school_id,
        branch_id=branch_id or driver.branch_id,
        driver_id=driver_id,
        vehicle_id=vehicle_id,
        plate=plate,
        kind=cleaned,
        occurred_on=occurred_on,
        source=source or "traffitech",
        ticket_number=ticket_number.strip(),
        amount_text=amount_text.strip(),
        raw_text=raw_text.strip(),
    )
    session.add(row)
    session.flush()
    refresh_needs(session, school_id, driver_id)
    return row


def _counts(session: Session, school_id: str, driver_id: str) -> dict[str, int]:
    rows = session.scalars(
        select(RoadOffence).where(RoadOffence.school_id == school_id, RoadOffence.driver_id == driver_id)
    ).all()
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.kind] = counts.get(row.kind, 0) + 1
    return counts


def refresh_needs(session: Session, school_id: str, driver_id: str) -> list[RefresherNeed]:
    wanted = recommend(_counts(session, school_id, driver_id))
    existing = list(
        session.scalars(
            select(RefresherNeed).where(
                RefresherNeed.school_id == school_id,
                RefresherNeed.driver_id == driver_id,
                RefresherNeed.status == "open",
            )
        ).all()
    )
    by_topic = {row.topic: row for row in existing}
    kept = []
    for item in wanted:
        row = by_topic.get(item["topic"])
        if row is None:
            row = RefresherNeed(
                school_id=school_id,
                driver_id=driver_id,
                topic=item["topic"],
                reason=item["reason"],
                offence_count=item["offence_count"],
            )
            session.add(row)
        else:
            row.reason = item["reason"]
            row.offence_count = item["offence_count"]
        kept.append(row)
    session.flush()
    return kept


def list_offences(session: Session, school_id: str, driver_id: str | None = None) -> list[RoadOffence]:
    stmt = select(RoadOffence).where(RoadOffence.school_id == school_id)
    if driver_id:
        stmt = stmt.where(RoadOffence.driver_id == driver_id)
    return list(session.scalars(stmt.order_by(RoadOffence.occurred_on.desc())).all())


def driver_report(session: Session, school_id: str, driver_id: str) -> dict:
    driver = session.scalar(select(Driver).where(Driver.school_id == school_id, Driver.driver_id == driver_id))
    if driver is None:
        raise KeyError(f"Driver not found: {driver_id}")
    offences = list_offences(session, school_id, driver_id)
    counts = _counts(session, school_id, driver_id)
    needs = list(
        session.scalars(
            select(RefresherNeed).where(RefresherNeed.school_id == school_id, RefresherNeed.driver_id == driver_id)
        ).all()
    )
    lines = [
        f"{driver.full_name} ({driver.driver_id})",
        f"Offences on file: {len(offences)}.",
    ]
    for kind, count in sorted(counts.items()):
        lines.append(f"- {kind.replace('_', ' ')}: {count}")
    if not needs:
        lines.append("No refresher is open. Keep the yard rule and the walk-round.")
    for need in needs:
        lines.append(f"{need.status.upper()} {need.topic}: {need.reason}")
    lines.append("This is the company's record. It is not a police or DVLA certificate.")
    return {
        "driver_id": driver.driver_id,
        "full_name": driver.full_name,
        "branch_id": driver.branch_id,
        "counts": counts,
        "offences": [_public_offence(row) for row in offences],
        "needs": [_public_need(row) for row in needs],
        "text": "\n".join(lines),
    }


def company_report(session: Session, school_id: str) -> dict:
    drivers = list(session.scalars(select(Driver).where(Driver.school_id == school_id)).all())
    people = []
    for driver in drivers:
        counts = _counts(session, school_id, driver.driver_id)
        if not counts:
            continue
        people.append(
            {
                "driver_id": driver.driver_id,
                "full_name": driver.full_name,
                "branch_id": driver.branch_id,
                "total": sum(counts.values()),
                "counts": counts,
                "needs": recommend(counts),
            }
        )
    people.sort(key=lambda item: item["total"], reverse=True)
    return {"drivers": people, "drivers_with_offences": len(people)}


def close_need(session: Session, school_id: str, need_id: int, status: str) -> RefresherNeed:
    row = session.get(RefresherNeed, need_id)
    if row is None or row.school_id != school_id:
        raise KeyError("Refresher not found")
    if status not in {"scheduled", "done", "open"}:
        raise ValueError("Status is open, scheduled, or done")
    row.status = status
    session.flush()
    return row


def _public_offence(row: RoadOffence) -> dict:
    return {
        "id": row.id,
        "driver_id": row.driver_id,
        "branch_id": row.branch_id,
        "vehicle_id": row.vehicle_id,
        "plate": row.plate,
        "kind": row.kind,
        "occurred_on": row.occurred_on.isoformat(),
        "source": row.source,
        "ticket_number": row.ticket_number,
        "amount_text": row.amount_text,
    }


def _public_need(row: RefresherNeed) -> dict:
    return {
        "id": row.id,
        "driver_id": row.driver_id,
        "topic": row.topic,
        "reason": row.reason,
        "offence_count": row.offence_count,
        "status": row.status,
    }
