from datetime import date

from complydrive.db.models import OutboundMessage
from complydrive.services.messaging import whatsapp_link
from complydrive.services.notices import record_notice
from complydrive.services.reminders import dispatch_queued_reminders, plan_baseline_reminders
from complydrive.services.renewal_desk import book_seat, certificate_text, create_class, mark_attended
from complydrive.services.yard import assign_lesson, yard_gate
from complydrive.store.compliance_store import ComplianceStore


def test_whatsapp_link_uses_ghana_digits():
    link = whatsapp_link("233201234567", "Hold the car")
    assert link.startswith("https://wa.me/233201234567?text=")
    assert "sms" not in link


def test_yard_holds_overdue_car_and_allows_a_current_one(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        gate = yard_gate(store.session, store.school_id, reference_date)
        by_id = {row["vehicle_id"]: row for row in gate["vehicles"]}
        assert by_id["veh001"]["may_leave"] is False
        assert by_id["veh002"]["may_leave"] is True
        try:
            assign_lesson(
                store.session,
                school_id=store.school_id,
                vehicle_id="veh001",
                driver_id="drv002",
                student_name="Ama",
                scheduled_for=reference_date,
            )
            raised = False
        except ValueError:
            raised = True
        assert raised
        lesson = assign_lesson(
            store.session,
            school_id=store.school_id,
            vehicle_id="veh002",
            driver_id="drv002",
            student_name="Ama",
            scheduled_for=reference_date,
        )
        assert lesson.student_name == "Ama"
    finally:
        store.close()


def test_dispatch_prepares_email_whatsapp_and_sms(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        plan_baseline_reminders(store.session, store.school_id, today=reference_date)
        sent = dispatch_queued_reminders(store.session, store.school_id, today=reference_date)
        store.session.commit()
        assert sent >= 1
        rows = store.session.query(OutboundMessage).all()
        channels = {row.channel for row in rows}
        assert "email" in channels
        assert "whatsapp" in channels
        assert "sms" in channels
        assert all(row.channel != "sms_stub" for row in rows)
        assert any(row.link.startswith("https://wa.me/") for row in rows)
        assert any(row.link.startswith("mailto:") for row in rows)
        sms_rows = [row for row in rows if row.channel == "sms"]
        assert sms_rows
        assert all(row.link.startswith("sms:+") and row.status == "ready" for row in sms_rows)
        sms_numbers = {row.recipient for row in sms_rows}
        assert "233201234567" in sms_numbers
        assert "233244111222" not in sms_numbers
    finally:
        store.close()


def test_sms_gateway_marks_sent_when_the_webhook_accepts(reference_date, temp_db, monkeypatch):
    calls = []

    class _Response:
        def raise_for_status(self):
            return None

    def _post(url, json, timeout):
        calls.append((url, json, timeout))
        return _Response()

    monkeypatch.setenv("COMPLYDRIVE_SMS_WEBHOOK", "https://sms.example/send")
    monkeypatch.setattr("complydrive.services.messaging.httpx.post", _post)
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        plan_baseline_reminders(store.session, store.school_id, today=reference_date)
        dispatch_queued_reminders(store.session, store.school_id, today=reference_date)
        store.session.commit()
        sms_rows = store.session.query(OutboundMessage).filter_by(channel="sms").all()
        assert sms_rows
        assert all(row.status == "sent" for row in sms_rows)
        assert calls
        assert calls[0][0] == "https://sms.example/send"
        assert calls[0][1]["to"].startswith("233")
    finally:
        store.close()


def test_renewal_attendance_writes_a_school_record(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        classroom = create_class(
            store.session,
            school_id=store.school_id,
            title="Licence renewal programme",
            held_on=date(2026, 11, 12),
            fee_ghs=150,
        )
        booking = book_seat(
            store.session,
            school_id=store.school_id,
            class_id=classroom.id,
            full_name="Kojo Mensah",
            phone="233201111111",
            email="kojo@example.com",
        )
        mark_attended(store.session, school_id=store.school_id, booking_id=booking.id, paid=True)
        text = certificate_text(store.session, store.school_id, booking.id)
        assert "Kojo Mensah" in text
        assert "not a DVLA licence" in text
    finally:
        store.close()


def test_open_notice_holds_the_matching_car(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        record_notice(
            store.session,
            school_id=store.school_id,
            raw_text="GPS-MTTD ticket 99 for GR-5678-21 on 2026-11-10. Pay GH¢225.",
            today=reference_date,
        )
        store.session.commit()
        gate = yard_gate(store.session, store.school_id, reference_date)
        held = next(row for row in gate["vehicles"] if row["vehicle_id"] == "veh002")
        assert held["may_leave"] is False
        assert any("pay by 2026-11-24" in reason for reason in held["blocks"])
    finally:
        store.close()
