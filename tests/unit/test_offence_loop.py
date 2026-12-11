from datetime import date

from complydrive.db.models import Branch, Vehicle
from complydrive.services.offences import driver_report, recommend, record_offence
from complydrive.services.sync_inbox import apply_events
from complydrive.store.compliance_store import ComplianceStore


def test_two_branches_and_four_cars(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        branches = store.session.query(Branch).filter_by(school_id=store.school_id).count()
        cars = store.session.query(Vehicle).filter_by(school_id=store.school_id).count()
        assert branches == 2
        assert cars == 4
        home = {
            row.vehicle_id: row.branch_id
            for row in store.session.query(Vehicle).filter_by(school_id=store.school_id)
        }
        assert home["veh001"] == "branch-1"
        assert home["veh004"] == "branch-2"
    finally:
        store.close()


def test_repeat_speeding_opens_a_refresher(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        assert recommend({"speeding": 1}) == []
        record_offence(
            store.session,
            school_id=store.school_id,
            driver_id="drv002",
            kind="speeding",
            occurred_on=date(2026, 11, 1),
            ticket_number="T1",
            amount_text="as printed",
        )
        record_offence(
            store.session,
            school_id=store.school_id,
            driver_id="drv002",
            kind="speeding",
            occurred_on=date(2026, 11, 8),
            ticket_number="T2",
            amount_text="as printed",
        )
        report = driver_report(store.session, store.school_id, "drv002")
        topics = [item["topic"] for item in report["needs"]]
        assert "speed" in topics
        assert "Ama Serwaa" in report["text"]
        assert "not a police or DVLA certificate" in report["text"]
    finally:
        store.close()


def test_sync_applies_an_offence_once(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        event = {
            "event_id": "phone-event-1",
            "kind": "offence",
            "payload": {
                "driver_id": "drv001",
                "kind": "seatbelt",
                "occurred_on": "2026-11-02",
                "ticket_number": "ENV9",
            },
        }
        first = apply_events(store.session, school_id=store.school_id, device_id="phone", events=[event])
        second = apply_events(store.session, school_id=store.school_id, device_id="phone", events=[event])
        assert first["accepted"] == 1
        assert second["duplicate"] == 1
        report = driver_report(store.session, store.school_id, "drv001")
        assert report["counts"]["seatbelt"] == 1
    finally:
        store.close()
