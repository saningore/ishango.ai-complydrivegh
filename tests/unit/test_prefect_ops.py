from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from complydrive.api import main as api_main
from complydrive.db.models import DecisionSnapshot, Driver, KnowledgeDocument, OpsRun, OutboundMessage, School
from complydrive.knowledge.authority import content_hash
from complydrive.knowledge.fetch import FetchResult
from complydrive.services.morning_ops import run_monday_notes, run_morning_all
from complydrive.services.reminders import plan_baseline_reminders
from complydrive.services.renewals import record_renewal
from complydrive.services.source_watch import watch_official_sources
from complydrive.store.compliance_store import ComplianceStore


def _source(doc_key: str, name: str) -> dict:
    return {
        "source_name": name,
        "doc_key": doc_key,
        "title": f"{name} guidance",
        "url": "https://dvla.gov.gh/",
        "authority": "official",
        "category": "LICENCE",
        "allowed_hosts": ["dvla.gov.gh"],
        "required_terms": ["licence"],
        "stale_after_days": 180,
        "claim_types": ["procedure"],
    }


def _page(text: str) -> FetchResult:
    return FetchResult(
        True,
        "https://dvla.gov.gh/",
        "https://dvla.gov.gh/",
        200,
        text,
        content_hash(text),
        True,
        "quality passed",
    )


def _blocked() -> FetchResult:
    return FetchResult(False, "https://dvla.gov.gh/", "", 0, "", "", False, "fetch failed: TimeoutException")


def test_morning_run_isolates_a_failing_school_and_keeps_the_label_blank(reference_date, temp_db, monkeypatch):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        store.session.add(School(id="other-school", name="Other Academy", active=True))
        store.session.add(
            Driver(
                school_id="other-school",
                driver_id="drv-x",
                full_name="Kojo Mensah",
                phone="233200000000",
                licence_class="B",
                licence_expiry=date(2027, 1, 1),
            )
        )
        store.session.commit()
        school_id = store.school_id

        def boom(session, school_id, today=None, offsets=(30, 14, 7)):
            if school_id == "other-school":
                raise RuntimeError("bad phone")
            return plan_baseline_reminders(session, school_id, today, offsets)

        monkeypatch.setattr("complydrive.services.morning_ops.plan_baseline_reminders", boom)
        result = run_morning_all(reference_date)
        by_school = {row["school_id"]: row for row in result["results"]}
        assert by_school[school_id]["status"] == "success"
        assert by_school["other-school"]["status"] == "failed"
        assert result["failed"] == 1

        snapshots = list(
            store.session.scalars(select(DecisionSnapshot).where(DecisionSnapshot.school_id == school_id)).all()
        )
        store.session.expire_all()
        snapshots = list(
            store.session.scalars(select(DecisionSnapshot).where(DecisionSnapshot.school_id == school_id)).all()
        )
        assert snapshots
        assert all(row.outcome_was_late is None for row in snapshots)
        census = store.session.scalar(
            select(OpsRun).where(
                OpsRun.school_id == school_id,
                OpsRun.flow_name == "morning",
                OpsRun.status == "success",
            )
        )
        assert census is not None
        failed = store.session.scalar(
            select(OpsRun).where(OpsRun.school_id == "other-school", OpsRun.status == "failed")
        )
        assert failed is not None
        assert "bad phone" in failed.detail

        driver = store.session.scalar(select(Driver).where(Driver.school_id == school_id))
        assert driver is not None
        renewed_on = reference_date
        record_renewal(
            store.session,
            school_id=school_id,
            entity_type="driver",
            entity_id=driver.driver_id,
            doc_type="LICENCE",
            new_expiry=renewed_on + timedelta(days=365),
            renewed_on=renewed_on,
        )
        store.session.commit()
        labeled = store.session.scalar(
            select(DecisionSnapshot).where(
                DecisionSnapshot.school_id == school_id,
                DecisionSnapshot.entity_id == driver.driver_id,
                DecisionSnapshot.doc_type == "LICENCE",
                DecisionSnapshot.outcome_was_late.is_not(None),
            )
        )
        assert labeled is not None
    finally:
        store.close()


def test_monday_note_runs_only_on_monday(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        skipped = run_monday_notes(reference_date)
        assert reference_date.weekday() != 0
        assert skipped["skipped"] is True
        monday = reference_date - timedelta(days=reference_date.weekday())
        sent = run_monday_notes(monday)
        assert sent["skipped"] is False
        assert sent["failed"] == 0
        emails = store.session.scalar(
            select(func.count()).select_from(OutboundMessage).where(OutboundMessage.channel == "email")
        )
        store.session.expire_all()
        emails = store.session.scalar(
            select(func.count()).select_from(OutboundMessage).where(OutboundMessage.channel == "email")
        )
        assert emails >= 1
    finally:
        store.close()


def test_source_watch_retries_and_leaves_a_change_unapproved(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    calls = {"n": 0}
    body = "DVLA licence renewal guidance " + ("official text " * 40)
    changed = body + " fee table updated"

    def fetcher(source, **_kwargs):
        if source["doc_key"] == "blocked-page":
            return _blocked()
        calls["n"] += 1
        if calls["n"] < 3:
            return _blocked()
        return _page(body)

    try:
        first = watch_official_sources(
            sources=[_source("blocked-page", "Blocked"), _source("dvla-licence-renewal", "DVLA")],
            fetcher=fetcher,
            attempts=3,
            today=reference_date,
            notify_email="admin@complydrive.local",
        )
        assert calls["n"] == 3
        assert first["status"] == "failed"
        store.session.expire_all()
        doc = store.session.scalar(
            select(KnowledgeDocument).where(KnowledgeDocument.doc_key == "dvla-licence-renewal__live")
        )
        assert doc is not None
        assert doc.status == "pending_review"
        assert doc.reviewed_by is None
        notices = list(
            store.session.scalars(
                select(OutboundMessage).where(OutboundMessage.subject.contains("DVLA"))
            ).all()
        )
        assert len(notices) == 1

        second = watch_official_sources(
            sources=[_source("dvla-licence-renewal", "DVLA")],
            fetcher=lambda source, **_kwargs: _page(body),
            attempts=1,
            today=reference_date,
            notify_email="admin@complydrive.local",
        )
        assert second["results"][0]["notified"] is False
        store.session.expire_all()
        again = list(
            store.session.scalars(
                select(OutboundMessage).where(OutboundMessage.subject.contains("DVLA"))
            ).all()
        )
        assert len(again) == 1

        third = watch_official_sources(
            sources=[_source("dvla-licence-renewal", "DVLA")],
            fetcher=lambda source, **_kwargs: _page(changed),
            attempts=1,
            today=reference_date,
            notify_email="admin@complydrive.local",
        )
        assert third["results"][0]["notified"] is True
        store.session.expire_all()
        updated = store.session.scalar(
            select(KnowledgeDocument).where(KnowledgeDocument.doc_key == "dvla-licence-renewal__live")
        )
        assert updated is not None
        assert updated.status == "pending_review"
        assert updated.body == changed
    finally:
        store.close()


def test_ops_status_route_shows_the_last_success(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        run_morning_all(reference_date)
        with TestClient(api_main.app) as client:
            response = client.get("/compliance/ops/status")
        assert response.status_code == 200
        body = response.json()
        assert body["latest_status"] == "success"
        assert body["last_success_at"]
        assert body["census"]["observed_on"] == reference_date.isoformat()
        assert body["census"]["overdue_count"] >= 0
    finally:
        store.close()
