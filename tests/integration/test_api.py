from fastapi.testclient import TestClient

from complydrive.api import main as api_main
from complydrive.ml.risk import RiskScorer, train_and_save
from complydrive.store.compliance_store import ComplianceStore


def test_health(temp_db, reference_date, monkeypatch):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    train_and_save(store.renewal_history_frame())
    scorer = RiskScorer()
    scorer.load()
    monkeypatch.setattr(api_main, "get_store", lambda school_id=store.school_id: store)
    monkeypatch.setattr(api_main, "get_scorer", lambda: scorer)
    with TestClient(api_main.app) as client:
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


def test_dashboard_counts(temp_db, reference_date, monkeypatch):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    train_and_save(store.renewal_history_frame())
    scorer = RiskScorer()
    scorer.load()
    monkeypatch.setattr(api_main, "get_store", lambda school_id=store.school_id: store)
    monkeypatch.setattr(api_main, "get_scorer", lambda: scorer)
    with TestClient(api_main.app) as client:
        r = client.get("/compliance/dashboard")
        assert r.status_code == 200
        body = r.json()
        assert body["total_drivers"] == 5
        assert body["overdue_count"] >= 1


def test_get_driver_risk(temp_db, reference_date, monkeypatch):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    train_and_save(store.renewal_history_frame())
    scorer = RiskScorer()
    scorer.load()
    monkeypatch.setattr(api_main, "get_store", lambda school_id=store.school_id: store)
    monkeypatch.setattr(api_main, "get_scorer", lambda: scorer)
    with TestClient(api_main.app) as client:
        r = client.get("/compliance/drivers/drv004")
        assert r.status_code == 200
        assert r.json()["full_name"] == "Abena Owusu"
        r2 = client.get("/compliance/risk/drv004")
        assert r2.status_code == 200
        assert r2.json()["risk_band"] in ("low", "medium", "high")


def test_driver_not_found(temp_db, reference_date, monkeypatch):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    monkeypatch.setattr(api_main, "get_store", lambda school_id=store.school_id: store)
    with TestClient(api_main.app) as client:
        assert client.get("/compliance/drivers/missing").status_code == 404


def test_procedure_fees_knowledge_billing(temp_db, reference_date, monkeypatch):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    from complydrive.knowledge.ingest import run_knowledge_pipeline

    run_knowledge_pipeline(store.session, auto_approve=True)
    store.session.commit()
    monkeypatch.setattr(api_main, "get_store", lambda school_id=store.school_id: store)
    with TestClient(api_main.app) as client:
        assert client.get("/compliance/procedures/LICENCE").status_code == 200
        fees = client.get("/compliance/fees/sample").json()
        assert len(fees["fees"]) >= 1
        knowledge = client.get("/compliance/knowledge").json()
        assert knowledge["count"] >= 1
        sub = client.get("/billing/subscription").json()
        assert sub["plan"] == "starter"
        assert sub["status"] == "trialing"
        checkout = client.post("/billing/checkout", json={"plan": "growth"})
        assert checkout.status_code == 200
        assert "checkout_url" in checkout.json()


def test_reminders_and_assistant_endpoints(temp_db, reference_date, monkeypatch):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    from complydrive.knowledge.ingest import run_knowledge_pipeline

    run_knowledge_pipeline(store.session, auto_approve=True)
    store.session.commit()
    monkeypatch.setattr(api_main, "get_store", lambda school_id=store.school_id: store)
    with TestClient(api_main.app) as client:
        plan = client.post("/compliance/reminders/plan")
        assert plan.status_code == 200
        assert plan.json()["queued"] >= 1
        ask = client.post("/compliance/assistant/ask", params={"question": "What is overdue at the school?"})
        assert ask.status_code == 200
        assert "overdue" in ask.json()["answer"].lower()
