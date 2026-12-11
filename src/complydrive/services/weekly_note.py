"""A note the owner can forward: what the yard held, and what the desk booked."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from complydrive.db.models import LessonAssignment, RenewalBooking, School, Subscription
from complydrive.services.messaging import queue_email, queue_whatsapp, school_emails
from complydrive.services.yard import yard_gate


def weekly_note(session: Session, school_id: str, today: date) -> dict:
    gate = yard_gate(session, school_id, today)
    week_end = today + timedelta(days=7)
    lessons = int(
        session.scalar(
            select(func.count())
            .select_from(LessonAssignment)
            .where(
                LessonAssignment.school_id == school_id,
                LessonAssignment.scheduled_for >= today,
                LessonAssignment.scheduled_for < week_end,
            )
        )
        or 0
    )
    certified = int(
        session.scalar(
            select(func.count())
            .select_from(RenewalBooking)
            .where(RenewalBooking.school_id == school_id, RenewalBooking.status == "certified")
        )
        or 0
    )
    paid = int(
        session.scalar(
            select(func.count())
            .select_from(RenewalBooking)
            .where(RenewalBooking.school_id == school_id, RenewalBooking.paid.is_(True))
        )
        or 0
    )
    school = session.get(School, school_id)
    fee = session.scalar(select(Subscription.amount_ghs).where(Subscription.school_id == school_id))
    held_plates = [row["plate_number"] for row in gate["vehicles"] if not row["may_leave"]]
    lines = [
        f"{school.name if school else school_id} — week of {today.isoformat()}",
        f"Cars that may leave: {gate['vehicles_ready']}. Cars held: {gate['vehicles_held']}.",
    ]
    if held_plates:
        lines.append("Held: " + ", ".join(held_plates) + ".")
    lines.append(f"Lessons on the board for the next 7 days: {lessons}.")
    lines.append(f"Renewal records written: {certified}. Seats marked paid: {paid}.")
    if school and school.momo_number:
        lines.append(f"MoMo for class fees: {school.momo_number}.")
    if fee is not None:
        lines.append(f"School software fee on the account: GH¢{fee:.0f} a month.")
    lines.append("This note is the school's own count. It is not a DVLA or police record.")
    text = "\n".join(lines)
    return {
        "text": text,
        "vehicles_ready": gate["vehicles_ready"],
        "vehicles_held": gate["vehicles_held"],
        "lessons": lessons,
        "certified": certified,
        "paid_seats": paid,
    }


def send_weekly_note(session: Session, school_id: str, today: date) -> dict:
    note = weekly_note(session, school_id, today)
    school = session.get(School, school_id)
    subject = f"ComplyDrive week of {today.isoformat()}"
    sent = {"email": 0, "whatsapp": 0}
    for email in school_emails(session, school_id) or ["outbox@complydrive.local"]:
        queue_email(session, school_id, email, subject, note["text"])
        sent["email"] += 1
    if school and school.whatsapp and queue_whatsapp(session, school_id, school.whatsapp, note["text"]):
        sent["whatsapp"] += 1
    session.flush()
    return {"sent": sent, "text": note["text"]}
