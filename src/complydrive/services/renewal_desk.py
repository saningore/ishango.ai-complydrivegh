"""Renewal classes: the programme a certified school records for a driver."""

from __future__ import annotations

from datetime import date
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from complydrive.db.models import RenewalBooking, RenewalClass
from complydrive.services.yard import school_display_name


def create_class(
    session: Session,
    *,
    school_id: str,
    title: str,
    held_on: date,
    capacity: int = 20,
    fee_ghs: float = 0.0,
) -> RenewalClass:
    row = RenewalClass(
        school_id=school_id,
        title=title.strip() or "Licence renewal programme",
        held_on=held_on,
        capacity=max(1, capacity),
        fee_ghs=max(0.0, fee_ghs),
    )
    session.add(row)
    session.flush()
    return row


def list_classes(session: Session, school_id: str) -> list[RenewalClass]:
    return list(
        session.scalars(
            select(RenewalClass)
            .where(RenewalClass.school_id == school_id)
            .order_by(RenewalClass.held_on.desc())
        ).all()
    )


def _seat_count(session: Session, class_id: int) -> int:
    return int(
        session.scalar(
            select(func.count()).select_from(RenewalBooking).where(RenewalBooking.class_id == class_id)
        )
        or 0
    )


def book_seat(
    session: Session,
    *,
    school_id: str,
    class_id: int,
    full_name: str,
    phone: str = "",
    email: str = "",
    momo_reference: str = "",
) -> RenewalBooking:
    classroom = session.get(RenewalClass, class_id)
    if classroom is None or classroom.school_id != school_id:
        raise KeyError("Class not found")
    if _seat_count(session, class_id) >= classroom.capacity:
        raise ValueError("This class is full")
    row = RenewalBooking(
        school_id=school_id,
        class_id=class_id,
        full_name=full_name.strip(),
        phone=phone.strip(),
        email=email.strip(),
        momo_reference="".join(ch for ch in momo_reference if ch.isalnum())[:64],
        status="booked",
    )
    session.add(row)
    session.flush()
    return row


def mark_attended(session: Session, *, school_id: str, booking_id: int, paid: bool = False) -> RenewalBooking:
    row = session.get(RenewalBooking, booking_id)
    if row is None or row.school_id != school_id:
        raise KeyError("Booking not found")
    row.status = "certified"
    row.paid = paid or row.paid
    if not row.certificate_code:
        row.certificate_code = uuid4().hex[:10].upper()
    session.flush()
    return row


def certificate_text(session: Session, school_id: str, booking_id: int) -> str:
    row = session.get(RenewalBooking, booking_id)
    if row is None or row.school_id != school_id:
        raise KeyError("Booking not found")
    if row.status != "certified" or not row.certificate_code:
        raise ValueError("Attendance has not been recorded, so there is no training record yet")
    classroom = session.get(RenewalClass, row.class_id)
    school = school_display_name(session, school_id)
    title = classroom.title if classroom else "Licence renewal programme"
    held = classroom.held_on.isoformat() if classroom else ""
    return (
        f"Training record {row.certificate_code}\n"
        f"School: {school}\n"
        f"Programme: {title}\n"
        f"Attendee: {row.full_name}\n"
        f"Date: {held}\n"
        f"Phone: {row.phone or 'not recorded'}\n"
        f"Email: {row.email or 'not recorded'}\n\n"
        "This is the school's own record that the person attended a programme the school ran. "
        "It is not a DVLA licence. The driver still renews in person at DVLA after any eye test "
        "the Authority requires. Confirm the school is certified before treating this as the "
        "evidence in L.I. 2519.\n"
        f"Anyone with the code can open /r/{row.certificate_code}."
    )


def list_bookings(session: Session, school_id: str, class_id: int | None = None) -> list[RenewalBooking]:
    stmt = select(RenewalBooking).where(RenewalBooking.school_id == school_id)
    if class_id is not None:
        stmt = stmt.where(RenewalBooking.class_id == class_id)
    return list(session.scalars(stmt.order_by(RenewalBooking.created_at.desc())).all())
