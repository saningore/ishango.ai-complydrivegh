from datetime import date

from complydrive.db.models import PracticeAttempt
from complydrive.services.directory import listed_schools, record_by_code, update_offer
from complydrive.services.evidence import record_clearance
from complydrive.services.practice import mastery_report
from complydrive.services.renewal_desk import book_seat, create_class, mark_attended
from complydrive.services.weekly_note import weekly_note
from complydrive.services.yard import yard_gate
from complydrive.store.compliance_store import ComplianceStore


def test_public_record_and_school_list(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        classroom = create_class(
            store.session,
            school_id=store.school_id,
            title="Licence renewal programme",
            held_on=date(2026, 11, 12),
        )
        booking = book_seat(
            store.session,
            school_id=store.school_id,
            class_id=classroom.id,
            full_name="Kojo Mensah",
            momo_reference="MOMO12345",
        )
        assert booking.momo_reference == "MOMO12345"
        mark_attended(store.session, school_id=store.school_id, booking_id=booking.id, paid=True)
        found = record_by_code(store.session, booking.certificate_code)
        assert found["attendee"] == "Kojo Mensah"
        assert "not a DVLA licence" in found["disclaimer"]
        update_offer(
            store.session,
            store.school_id,
            town="Accra",
            whatsapp="233201234567",
            momo_number="233201234567",
            listed=True,
        )
        names = [row["name"] for row in listed_schools(store.session)]
        assert "San Drive Academy" in names
    finally:
        store.close()


def test_photo_of_a_new_sticker_clears_the_hold(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        content = b"\xff\xd8\xff" + b"photo-of-sticker" * 8
        record_clearance(
            store.session,
            school_id=store.school_id,
            entity_type="vehicle",
            entity_id="veh001",
            doc_type="ROADWORTHY",
            new_expiry=date(2027, 7, 1),
            today=reference_date,
            note="New sticker",
            filename="sticker.jpg",
            content=content,
        )
        record_clearance(
            store.session,
            school_id=store.school_id,
            entity_type="vehicle",
            entity_id="veh001",
            doc_type="INSURANCE",
            new_expiry=date(2027, 7, 1),
            today=reference_date,
            note="New cover",
            filename="cover.jpg",
            content=content,
        )
        gate = yard_gate(store.session, store.school_id, reference_date)
        car = next(row for row in gate["vehicles"] if row["vehicle_id"] == "veh001")
        assert car["may_leave"] is True
        assert any(row["code"] == "*220#" for row in gate["checks"])
    finally:
        store.close()


def test_topic_model_stays_shut_then_opens(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        early = mastery_report(store.session, store.school_id)
        assert early["model_open"] is False
        for index in range(30):
            store.session.add(
                PracticeAttempt(
                    school_id=store.school_id,
                    learner_name="Ama",
                    topic="following" if index < 15 else "seatbelt",
                    correct=index >= 15,
                )
            )
        store.session.flush()
        report = mastery_report(store.session, store.school_id)
        assert report["model_open"] is True
        assert report["method"] == "logistic_regression"
        assert report["weakest"][0] == "following"
    finally:
        store.close()


def test_weekly_note_names_a_held_car(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        note = weekly_note(store.session, store.school_id, reference_date)
        assert "GR-1234-20" in note["text"]
        assert "not a DVLA or police record" in note["text"]
    finally:
        store.close()
