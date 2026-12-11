"""Yard gate, renewal classes, and pasted police notices."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from complydrive.api.deps import require_api_key
from complydrive.api.store_access import get_store
from complydrive.db.models import Driver
from complydrive.services.audit import log_event
from complydrive.services.directory import update_offer
from complydrive.services.evidence import record_clearance
from complydrive.services.messaging import list_messages
from complydrive.services.notices import clear_notice, list_notices, notice_public, record_notice
from complydrive.services.ops_runs import school_ops_status
from complydrive.services.renewal_desk import (
    book_seat,
    certificate_text,
    create_class,
    list_bookings,
    list_classes,
    mark_attended,
)
from complydrive.services.weekly_note import send_weekly_note, weekly_note
from complydrive.services.yard import assign_lesson, yard_gate

router = APIRouter(tags=["school-ops"])


class LessonBody(BaseModel):
    vehicle_id: str
    driver_id: str
    student_name: str = Field(min_length=2)
    scheduled_for: date | None = None


class ClassBody(BaseModel):
    title: str = "Licence renewal programme"
    held_on: date
    capacity: int = 20
    fee_ghs: float = 0


class BookingBody(BaseModel):
    full_name: str = Field(min_length=2)
    phone: str = ""
    email: str = ""
    momo_reference: str = ""


class AttendBody(BaseModel):
    paid: bool = False


class NoticeBody(BaseModel):
    raw_text: str = Field(min_length=8)


@router.get("/compliance/yard")
def get_yard(school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    return yard_gate(store.session, store.school_id, store.today)


@router.get("/compliance/messages")
def get_messages(school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    rows = list_messages(store.session, store.school_id)
    return {
        "count": len(rows),
        "items": [
            {
                "id": row.id,
                "channel": row.channel,
                "recipient": row.recipient,
                "subject": row.subject,
                "body": row.body,
                "link": row.link,
                "status": row.status,
            }
            for row in rows
        ],
    }


@router.post("/compliance/lessons")
def post_lesson(body: LessonBody, school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    when = body.scheduled_for or store.today
    try:
        row = assign_lesson(
            store.session,
            school_id=store.school_id,
            vehicle_id=body.vehicle_id,
            driver_id=body.driver_id,
            student_name=body.student_name,
            scheduled_for=when,
        )
        log_event(
            store.session,
            school_id=store.school_id,
            action="lesson_assigned",
            entity_id=body.vehicle_id,
            detail=body.student_name,
        )
        store.session.commit()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "id": row.id,
        "vehicle_id": row.vehicle_id,
        "driver_id": row.driver_id,
        "student_name": row.student_name,
        "scheduled_for": row.scheduled_for.isoformat(),
        "warning": row.warning,
    }


@router.post("/compliance/renewal-classes")
def post_class(body: ClassBody, school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    row = create_class(
        store.session,
        school_id=store.school_id,
        title=body.title,
        held_on=body.held_on,
        capacity=body.capacity,
        fee_ghs=body.fee_ghs,
    )
    store.session.commit()
    return {"id": row.id, "title": row.title, "held_on": row.held_on.isoformat(), "fee_ghs": row.fee_ghs}


@router.get("/compliance/renewal-classes")
def get_classes(school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    rows = list_classes(store.session, store.school_id)
    bookings = list_bookings(store.session, store.school_id)
    return {
        "classes": [
            {
                "id": row.id,
                "title": row.title,
                "held_on": row.held_on.isoformat(),
                "capacity": row.capacity,
                "fee_ghs": row.fee_ghs,
                "booked": sum(1 for item in bookings if item.class_id == row.id),
            }
            for row in rows
        ],
        "bookings": [
            {
                "id": item.id,
                "class_id": item.class_id,
                "full_name": item.full_name,
                "phone": item.phone,
                "email": item.email,
                "status": item.status,
                "paid": item.paid,
                "certificate_code": item.certificate_code,
            }
            for item in bookings
        ],
    }


@router.post("/compliance/renewal-classes/{class_id}/book")
def post_booking(class_id: int, body: BookingBody, school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    try:
        row = book_seat(
            store.session,
            school_id=store.school_id,
            class_id=class_id,
            full_name=body.full_name,
            phone=body.phone,
            email=body.email,
            momo_reference=body.momo_reference,
        )
        store.session.commit()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": row.id, "status": row.status}


@router.post("/compliance/renewal-bookings/{booking_id}/attend")
def post_attend(booking_id: int, body: AttendBody, school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    try:
        row = mark_attended(store.session, school_id=store.school_id, booking_id=booking_id, paid=body.paid)
        store.session.commit()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"id": row.id, "status": row.status, "certificate_code": row.certificate_code}


@router.get("/compliance/renewal-bookings/{booking_id}/certificate", response_class=PlainTextResponse)
def get_certificate(booking_id: int, school_id: str = Depends(require_api_key)) -> str:
    store = get_store(school_id)
    try:
        return certificate_text(store.session, store.school_id, booking_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/compliance/notices")
def post_notice(body: NoticeBody, school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    try:
        row = record_notice(store.session, school_id=store.school_id, raw_text=body.raw_text, today=store.today)
        store.session.commit()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return notice_public(row, store.today)


@router.get("/compliance/notices")
def get_notices(school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    rows = list_notices(store.session, store.school_id)
    return {"count": len(rows), "items": [notice_public(row, store.today) for row in rows]}


@router.post("/compliance/notices/{notice_id}/clear")
def post_clear_notice(notice_id: int, school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    try:
        row = clear_notice(store.session, school_id=store.school_id, notice_id=notice_id)
        store.session.commit()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"id": row.id, "status": row.status}


class OfferBody(BaseModel):
    town: str = ""
    whatsapp: str = ""
    momo_number: str = ""
    listed: bool = False


class BirthdayBody(BaseModel):
    date_of_birth: date


@router.post("/compliance/evidence")
async def post_evidence(
    entity_type: str = Form(),
    entity_id: str = Form(),
    doc_type: str = Form(),
    new_expiry: date = Form(),
    note: str = Form(default=""),
    photo: UploadFile = File(),
    school_id: str = Depends(require_api_key),
) -> dict:
    store = get_store(school_id)
    content = await photo.read()
    try:
        row = record_clearance(
            store.session,
            school_id=store.school_id,
            entity_type=entity_type,
            entity_id=entity_id,
            doc_type=doc_type,
            new_expiry=new_expiry,
            today=store.today,
            note=note,
            filename=photo.filename or "document",
            content=content,
        )
        log_event(
            store.session,
            school_id=store.school_id,
            action="document_cleared",
            entity_id=entity_id,
            detail=f"{row.doc_type} {row.new_expiry.isoformat()}",
        )
        store.session.commit()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"id": row.id, "doc_type": row.doc_type, "new_expiry": row.new_expiry.isoformat()}


@router.get("/compliance/ops/status")
def ops_status(school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    return school_ops_status(store.session, store.school_id, store.today)


@router.get("/compliance/weekly-note")
def get_weekly_note(school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    return weekly_note(store.session, store.school_id, store.today)


@router.post("/compliance/weekly-note/send")
def post_weekly_note(school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    result = send_weekly_note(store.session, store.school_id, store.today)
    store.session.commit()
    return result


@router.post("/compliance/offer")
def post_offer(body: OfferBody, school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    try:
        school = update_offer(
            store.session,
            store.school_id,
            town=body.town,
            whatsapp=body.whatsapp,
            momo_number=body.momo_number,
            listed=body.listed,
        )
        store.session.commit()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "town": school.town,
        "whatsapp": school.whatsapp,
        "momo_number": school.momo_number,
        "listed": school.listed,
    }


@router.post("/compliance/drivers/{driver_id}/birthday")
def post_birthday(driver_id: str, body: BirthdayBody, school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    driver = store.session.scalar(
        select(Driver).where(Driver.school_id == store.school_id, Driver.driver_id == driver_id)
    )
    if driver is None:
        raise HTTPException(status_code=404, detail="Driver not found")
    driver.date_of_birth = body.date_of_birth
    store.session.commit()
    return {"driver_id": driver.driver_id, "date_of_birth": driver.date_of_birth.isoformat()}
