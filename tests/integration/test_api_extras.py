from datetime import date

from fastapi.testclient import TestClient

from complydrive.api import main as api_main
from complydrive.ml.risk import RiskScorer, train_and_save
from complydrive.store.compliance_store import ComplianceStore


def _client(store, monkeypatch):
    train_and_save(store.renewal_history_frame())
    scorer = RiskScorer()
    scorer.load()
    monkeypatch.setattr(api_main, "get_store", lambda school_id=store.school_id: store)
    monkeypatch.setattr(api_main, "get_scorer", lambda: scorer)
    return TestClient(api_main.app)


def test_score_digest_export_quality_ready(temp_db, reference_date, monkeypatch):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    with _client(store, monkeypatch) as client:
        score = client.get("/compliance/score")
        assert score.status_code == 200
        assert 0 <= score.json()["score"] <= 100

        digest = client.get("/compliance/digest/weekly")
        assert digest.status_code == 200
        assert "action_items" in digest.json()

        export = client.get("/compliance/export/documents.csv")
        assert export.status_code == 200
        assert "text/csv" in export.headers["content-type"]
        assert "LICENCE" in export.text

        quality = client.get("/compliance/data-quality")
        assert quality.status_code == 200
        assert quality.json()["ok"] is True

        ready = client.get("/health/ready")
        assert ready.status_code == 200
        assert ready.json()["status"] in {"ready", "degraded"}


def test_record_renewal_and_audit(temp_db, reference_date, monkeypatch):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    with _client(store, monkeypatch) as client:
        body = {
            "entity_type": "driver",
            "entity_id": "drv004",
            "doc_type": "LICENCE",
            "new_expiry": "2027-11-10",
            "renewed_on": "2026-11-10",
            "actor": "integration",
        }
        r = client.post("/compliance/renewals/record", json=body)
        assert r.status_code == 200
        assert r.json()["was_late"] is True

        audit = client.get("/compliance/audit")
        assert audit.status_code == 200
        actions = [i["action"] for i in audit.json()["items"]]
        assert "record_renewal" in actions
