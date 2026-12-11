from fastapi.testclient import TestClient

from complydrive.api import main as api_main
from complydrive.config import get_database_url
from complydrive.db.models import KnowledgeDocument
from complydrive.knowledge.authority import content_hash
from complydrive.knowledge.ingest import run_knowledge_pipeline
from complydrive.knowledge.review import review_document
from complydrive.ml.policy import score_open_days
from complydrive.services.offline_pack import build_offline_pack
from complydrive.store.compliance_store import ComplianceStore
from complydrive.utils.time import utc_now


def test_supabase_uri_uses_psycopg_driver(monkeypatch):
    monkeypatch.setenv(
        "COMPLYDRIVE_DATABASE_URL",
        "postgresql://postgres.ref:secret@aws-0-eu.pooler.supabase.com:5432/postgres?sslmode=require",
    )
    assert get_database_url().startswith("postgresql+psycopg://postgres.ref:secret@")
    assert "sslmode=require" in get_database_url()


def test_supabase_uri_adds_sslmode_when_missing(monkeypatch):
    monkeypatch.setenv(
        "COMPLYDRIVE_DATABASE_URL",
        "postgresql://postgres.ref:secret@aws-0-eu.pooler.supabase.com:6543/postgres",
    )
    url = get_database_url()
    assert url.startswith("postgresql+psycopg://")
    assert url.endswith("?sslmode=require")


def test_production_rejects_published_password(monkeypatch):
    from complydrive.config import assert_production_secrets

    monkeypatch.setenv("COMPLYDRIVE_ENV", "production")
    monkeypatch.setenv("COMPLYDRIVE_AUTH_DISABLED", "0")
    monkeypatch.setenv("COMPLYDRIVE_SUPER_PASSWORD", "ChangeMe123!")
    try:
        assert_production_secrets()
    except RuntimeError as exc:
        assert "COMPLYDRIVE_SUPER_PASSWORD" in str(exc)
    else:
        raise AssertionError("default password was accepted")

    monkeypatch.setenv("COMPLYDRIVE_SUPER_PASSWORD", "a-real-secret-12")
    assert_production_secrets()


def test_pack_quotes_only_approved_live_extracts(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    body = (
        "Drivers renew a DVLA licence at the Driver and Vehicle Licensing Authority. "
        "The published licence fee on this page is GH?125."
    )
    try:
        run_knowledge_pipeline(store.session, auto_approve=True)
        store.session.commit()
        before = build_offline_pack(store)
        assert before["drivers"]
        assert before["vehicles"]
        assert before["extracts"] == []
        assert "GH?125" not in str(before)
        assert before["reminder_offsets"] == [30, 14, 7]

        store.session.add(
            KnowledgeDocument(
                doc_key="dvla-pack",
                source_name="DVLA",
                source_url="https://dvla.gov.gh/services",
                title="DVLA live extract",
                body=body,
                category="LICENCE",
                status="pending_review",
                fetched_at=utc_now(),
                authority="official",
                fetch_status="live",
                quality_ok=True,
                quality_notes="quality passed",
                content_hash=content_hash(body),
                stale_after_days=180,
            )
        )
        store.session.flush()
        review_document(store.session, "dvla-pack", approve=True, reviewer="ama")
        store.session.commit()

        pack = build_offline_pack(store)
        assert len(pack["extracts"]) == 1
        assert pack["extracts"][0]["source_url"] == "https://dvla.gov.gh/services"
        assert "GH?125" in pack["extracts"][0]["excerpt"]
        driver = next(
            row for row in pack["drivers"] if any(doc["doc_type"] == "LICENCE" for doc in row["documents"])
        )
        licence = next(doc for doc in driver["documents"] if doc["doc_type"] == "LICENCE")
        prob, band = score_open_days(licence["days_until_expiry"])
        assert driver["risk_band"] == band
        assert driver["risk_score"] == round(prob, 4)
    finally:
        store.close()


def test_offline_pack_route(temp_db, reference_date, monkeypatch):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    monkeypatch.setattr(api_main, "get_store", lambda school_id=store.school_id: store)
    try:
        with TestClient(api_main.app) as client:
            response = client.get("/compliance/offline/pack")
        assert response.status_code == 200
        body = response.json()
        assert body["school_id"] == store.school_id
        assert body["due_soon_days"] == 30
        assert isinstance(body["drivers"], list)
        assert isinstance(body["extracts"], list)
    finally:
        store.close()


def test_postgres_engine_pings(monkeypatch):
    from complydrive.db.session import get_engine, reset_engine_cache

    reset_engine_cache()
    monkeypatch.delenv("COMPLYDRIVE_DATABASE_URL", raising=False)
    engine = get_engine("postgresql+psycopg://comply:comply@127.0.0.1:1/complydrive")
    try:
        assert engine.dialect.name == "postgresql"
        assert engine.pool._pre_ping is True
    finally:
        reset_engine_cache()
