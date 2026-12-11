"""Email, WhatsApp, and SMS. Email and WhatsApp stay free. SMS opens the phone, or a gateway if one is configured."""

from __future__ import annotations

import os
import re
import smtplib
from datetime import date
from email.message import EmailMessage
from urllib.parse import quote

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.config import DATA_DIR
from complydrive.db.models import Driver, Membership, OutboundMessage, User, Vehicle
from complydrive.utils.time import utc_now


def phone_digits(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("0") and len(digits) == 10:
        digits = "233" + digits[1:]
    return digits


def whatsapp_link(phone: str, text: str) -> str:
    digits = phone_digits(phone)
    if not digits:
        return ""
    return f"https://wa.me/{digits}?text={quote(text)}"


def mailto_link(email: str, subject: str, body: str) -> str:
    return f"mailto:{email}?subject={quote(subject)}&body={quote(body)}"


def sms_link(phone: str, text: str) -> str:
    digits = phone_digits(phone)
    if not digits:
        return ""
    return f"sms:+{digits}?body={quote(text)}"


def _sms_gateway(phone: str, body: str) -> str | None:
    """Send through COMPLYDRIVE_SMS_WEBHOOK. None means no gateway is configured."""
    webhook = os.environ.get("COMPLYDRIVE_SMS_WEBHOOK", "").strip()
    if not webhook:
        return None
    try:
        response = httpx.post(
            webhook,
            json={"to": phone_digits(phone), "message": body},
            timeout=10,
        )
        response.raise_for_status()
    except (httpx.HTTPError, OSError):
        return "failed"
    return "sent"


def school_emails(session: Session, school_id: str) -> list[str]:
    rows = session.execute(
        select(User.email)
        .join(Membership, Membership.user_id == User.id)
        .where(
            Membership.school_id == school_id,
            Membership.active.is_(True),
            User.active.is_(True),
        )
    ).all()
    found = [row[0] for row in rows if row[0]]
    extra = os.environ.get("COMPLYDRIVE_SCHOOL_EMAIL", "").strip()
    if extra and extra not in found:
        found.append(extra)
    return found


def _write_outbox(school_id: str, recipient: str, subject: str, body: str) -> None:
    folder = DATA_DIR / "outbox" / school_id
    folder.mkdir(parents=True, exist_ok=True)
    stamp = utc_now().strftime("%Y%m%d%H%M%S%f")
    safe = re.sub(r"[^a-z0-9]+", "-", recipient.lower())[:40]
    path = folder / f"{stamp}-{safe}.eml"
    message = EmailMessage()
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    path.write_text(message.as_string(), encoding="utf-8")


def _smtp_send(recipient: str, subject: str, body: str) -> bool:
    host = os.environ.get("COMPLYDRIVE_SMTP_HOST", "").strip()
    if not host:
        return False
    port = int(os.environ.get("COMPLYDRIVE_SMTP_PORT", "587"))
    user = os.environ.get("COMPLYDRIVE_SMTP_USER", "").strip()
    password = os.environ.get("COMPLYDRIVE_SMTP_PASSWORD", "")
    sender = os.environ.get("COMPLYDRIVE_SMTP_FROM", user or "yard@complydrive.local")
    email = EmailMessage()
    email["From"] = sender
    email["To"] = recipient
    email["Subject"] = subject
    email.set_content(body)
    with smtplib.SMTP(host, port, timeout=15) as smtp:
        if os.environ.get("COMPLYDRIVE_SMTP_TLS", "1") != "0":
            smtp.starttls()
        if user:
            smtp.login(user, password)
        smtp.send_message(email)
    return True


def queue_email(session: Session, school_id: str, recipient: str, subject: str, body: str) -> OutboundMessage:
    _write_outbox(school_id, recipient, subject, body)
    status = "ready"
    try:
        if _smtp_send(recipient, subject, body):
            status = "sent"
    except (OSError, smtplib.SMTPException):
        status = "failed"
    row = OutboundMessage(
        school_id=school_id,
        channel="email",
        recipient=recipient,
        subject=subject,
        body=body,
        link=mailto_link(recipient, subject, body),
        status=status,
    )
    session.add(row)
    return row


def queue_sms(session: Session, school_id: str, phone: str, body: str) -> OutboundMessage | None:
    link = sms_link(phone, body)
    if not link:
        return None
    row = OutboundMessage(
        school_id=school_id,
        channel="sms",
        recipient=phone_digits(phone),
        subject="",
        body=body,
        link=link,
        status=_sms_gateway(phone, body) or "ready",
    )
    session.add(row)
    return row


def queue_whatsapp(session: Session, school_id: str, phone: str, body: str) -> OutboundMessage | None:
    link = whatsapp_link(phone, body)
    if not link:
        return None
    row = OutboundMessage(
        school_id=school_id,
        channel="whatsapp",
        recipient=phone_digits(phone),
        subject="",
        body=body,
        link=link,
        status="ready",
    )
    session.add(row)
    return row


def fanout_reminders(session: Session, school_id: str, reminders: list, *, yard_text: str, today: date) -> int:
    """Office email, plus a WhatsApp link and an SMS for each driver reminder."""
    created = 0
    lines = [item.message for item in reminders]
    body = (
        f"ComplyDrive yard update for {today.isoformat()}\n\n"
        f"{yard_text}\n\n"
        "Documents in today's 30/14/7 window:\n"
        + ("\n".join(lines) if lines else "None today.")
    )
    subject = f"ComplyDrive yard update {today.isoformat()}"
    emails = school_emails(session, school_id)
    if not emails:
        emails = ["outbox@complydrive.local"]
    for email in emails:
        queue_email(session, school_id, email, subject, body)
        created += 1
    school_wa = os.environ.get("COMPLYDRIVE_SCHOOL_WHATSAPP", "").strip()
    if school_wa and queue_whatsapp(session, school_id, school_wa, body):
        created += 1
    overdue = [item for item in reminders if getattr(item, "offset_days", 0) < 0]
    school_sms = os.environ.get("COMPLYDRIVE_SCHOOL_SMS", "").strip()
    if school_sms and overdue and queue_sms(session, school_id, school_sms, yard_text):
        created += 1
    for item in reminders:
        if item.entity_type != "driver":
            continue
        driver = session.scalar(
            select(Driver).where(Driver.school_id == school_id, Driver.driver_id == item.entity_id)
        )
        if not driver:
            continue
        if queue_whatsapp(session, school_id, driver.phone, item.message):
            created += 1
        if item.offset_days < 0 and queue_sms(session, school_id, driver.phone, item.message):
            created += 1
    session.flush()
    return created


def list_messages(session: Session, school_id: str, limit: int = 40) -> list[OutboundMessage]:
    return list(
        session.scalars(
            select(OutboundMessage)
            .where(OutboundMessage.school_id == school_id)
            .order_by(OutboundMessage.created_at.desc())
            .limit(limit)
        ).all()
    )


def vehicle_plate(session: Session, school_id: str, vehicle_id: str) -> str:
    vehicle = session.scalar(
        select(Vehicle).where(Vehicle.school_id == school_id, Vehicle.vehicle_id == vehicle_id)
    )
    return vehicle.plate_number if vehicle else vehicle_id
