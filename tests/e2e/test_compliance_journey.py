"""End-to-end journey: pipeline → API → assistant → Gradio → billing."""

from fastapi.testclient import TestClient

from complydrive.api import main as api_main
from complydrive.ml.risk import RiskScorer
from complydrive.pipeline.etl import run_pipeline
from complydrive.store.compliance_store import ComplianceStore


def test_full_pipeline_school_admin_workflow(temp_db, reference_date, monkeypatch):
    result = run_pipeline(database_url=temp_db, auto_approve_knowledge=True)
    assert result["tables"]["renewals"] >= 50
    assert result["model"]["gate_open"] is False
    assert result["model"]["policy"] == "baseline_reminder_rule"
    assert result["knowledge"]["approved"] >= 1
    assert result["risk_scores_updated"] >= 1

    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    scorer = RiskScorer()
    assert scorer.load()
    monkeypatch.setattr(api_main, "get_store", lambda school_id=store.school_id: store)
    monkeypatch.setattr(api_main, "get_scorer", lambda: scorer)

    with TestClient(api_main.app) as client:
        dash = client.get("/compliance/dashboard").json()
        overdue = client.get("/compliance/overdue").json()
        assert dash["overdue_count"] == overdue["count"]

        worst_driver = "drv004"
        driver = client.get(f"/compliance/drivers/{worst_driver}").json()
        assert any(d["status"] == "OVERDUE" for d in driver["documents"])

        risk = client.get(f"/compliance/risk/{worst_driver}").json()
        assert 0 <= risk["risk_score"] <= 1

        ask = client.post("/compliance/assistant/ask", params={"question": "What is overdue?"})
        assert ask.status_code == 200
        assert "overdue" in ask.json()["answer"].lower()

        rag = client.post(
            "/compliance/assistant/ask",
            params={"question": "Tell me about DVLA licence renewal and NRSA safety"},
        )
        assert rag.status_code == 200
        body = rag.json()
        assert body["refused"] is True
        assert body["grounded"] is False
        assert "will not state" in body["answer"].lower()

        fees = client.get("/compliance/fees/sample").json()
        proc = client.get("/compliance/procedures/LICENCE").json()
        assert proc["doc_type"] == "LICENCE"
        assert fees["disclaimer"]

        reminders = client.post("/compliance/reminders/plan").json()
        assert reminders["queued"] >= 0
        dispatch = client.post("/compliance/reminders/dispatch").json()
        assert "sent" in dispatch

        batch = client.post("/compliance/risk/batch-score").json()
        assert batch["updated"] >= 1

        billing = client.get("/billing/subscription").json()
        assert billing["school_id"] == store.school_id

        score = client.get("/compliance/score").json()
        assert score["band"] in {"healthy", "watch", "critical"}
        digest = client.get("/compliance/digest/weekly").json()
        assert digest["compliance_score"]["score"] == score["score"]
        export = client.get("/compliance/export/documents.csv")
        assert export.status_code == 200 and "OVERDUE" in export.text or "OK" in export.text
        ready = client.get("/health/ready").json()
        assert ready["version"]


def test_mobile_driver_portal_loads(temp_db, reference_date, monkeypatch):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    scorer = RiskScorer()
    train = store.renewal_history_frame()
    from complydrive.ml.risk import train_and_save

    train_and_save(train)
    scorer.load()
    monkeypatch.setattr(api_main, "get_store", lambda school_id=store.school_id: store)
    monkeypatch.setattr(api_main, "get_scorer", lambda: scorer)
    with TestClient(api_main.app) as client:
        r = client.get("/app")
        assert r.status_code == 200


def test_branded_web_ui_loads(temp_db, reference_date, monkeypatch):
    from complydrive.config import SUPER_EMAIL, SUPER_PASSWORD

    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    monkeypatch.setattr(api_main, "get_store", lambda school_id=store.school_id: store)
    with TestClient(api_main.app) as client:
        login_page = client.get("/login")
        assert login_page.status_code == 200
        assert "Sign in" in login_page.text

        unauth = client.get("/", follow_redirects=False)
        assert unauth.status_code in {303, 307, 302}

        logged = client.post("/auth/login", json={"email": SUPER_EMAIL, "password": SUPER_PASSWORD})
        assert logged.status_code == 200

        page = client.get("/")
        assert page.status_code == 200
        assert "ComplyDrive" in page.text
        assert 'id="opsBanner"' in page.text
        assert "Morning run" in page.text
        assert "/static/css/app.css" in page.text
        assert 'rel="manifest"' in page.text
        css = client.get("/static/css/app.css")
        js = client.get("/static/js/app.js")
        assert css.status_code == 200 and "score-orb" in css.text and ".banner.ok" in css.text
        assert js.status_code == 200 and "serviceWorker" in js.text and "paintOps" in js.text
        manifest = client.get("/static/manifest.webmanifest")
        sw = client.get("/static/sw.js")
        icon = client.get("/static/icons/icon-192.png")
        assert manifest.status_code == 200 and "ComplyDrive" in manifest.text
        assert sw.status_code == 200 and "complydrive-shell" in sw.text
        assert icon.status_code == 200
        vehicles = client.get("/compliance/vehicles")
        assert vehicles.status_code == 200
        assert len(vehicles.json()) >= 1
