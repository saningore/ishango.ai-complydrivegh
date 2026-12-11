"""Public pages: a training record anyone with the code can open, and schools that asked to be listed."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.db.models import RenewalBooking, RenewalClass, School
from complydrive.services.messaging import phone_digits, whatsapp_link
from complydrive.services.yard import school_display_name


def record_by_code(session: Session, code: str) -> dict | None:
    cleaned = "".join(ch for ch in (code or "").upper() if ch.isalnum())
    if len(cleaned) < 6:
        return None
    row = session.scalar(
        select(RenewalBooking).where(
            RenewalBooking.certificate_code == cleaned,
            RenewalBooking.status == "certified",
        )
    )
    if row is None:
        return None
    classroom = session.get(RenewalClass, row.class_id)
    return {
        "code": row.certificate_code,
        "school": school_display_name(session, row.school_id),
        "school_id": row.school_id,
        "attendee": row.full_name,
        "programme": classroom.title if classroom else "Licence renewal programme",
        "held_on": classroom.held_on.isoformat() if classroom else "",
        "paid": bool(row.paid),
        "disclaimer": (
            "This is the school's record that the person attended. "
            "It is not a DVLA licence. The driver still renews in person."
        ),
    }


def listed_schools(session: Session) -> list[dict]:
    rows = list(session.scalars(select(School).where(School.listed.is_(True), School.active.is_(True))).all())
    cards = []
    for school in rows:
        link = whatsapp_link(school.whatsapp, f"Hello {school.name}, I would like a lesson or a renewal class.")
        cards.append(
            {
                "school_id": school.id,
                "name": school.name,
                "town": school.town,
                "whatsapp": phone_digits(school.whatsapp),
                "whatsapp_link": link,
                "momo_number": school.momo_number,
            }
        )
    return cards


def update_offer(
    session: Session,
    school_id: str,
    *,
    town: str,
    whatsapp: str,
    momo_number: str,
    listed: bool,
) -> School:
    school = session.get(School, school_id)
    if school is None:
        raise KeyError("School not found")
    school.town = town.strip()[:128]
    school.whatsapp = "".join(ch for ch in whatsapp if ch.isdigit())[:32]
    school.momo_number = "".join(ch for ch in momo_number if ch.isdigit())[:32]
    school.listed = bool(listed) and bool(school.town)
    if listed and not school.town:
        raise ValueError("Add the town before the school is listed")
    session.flush()
    return school
