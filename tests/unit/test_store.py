from complydrive.knowledge.ingest import run_knowledge_pipeline
from complydrive.store.compliance_store import ComplianceStore


def test_dashboard_and_overdue(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        dash = store.dashboard()
        overdue = store.overdue_documents()
        assert dash.overdue_count == len(overdue)
        assert dash.total_drivers == 5
    finally:
        store.close()


def test_get_vehicle_documents(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        vehicle = store.get_vehicle("veh001")
        assert vehicle is not None
        statuses = {d.doc_type: d.status for d in vehicle.documents}
        assert statuses["INSURANCE"] == "OVERDUE"
        assert statuses["ROADWORTHY"] == "OVERDUE"
    finally:
        store.close()


def test_knowledge_ingest_and_approve(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        result = run_knowledge_pipeline(store.session, auto_approve=True)
        store.session.commit()
        assert result["created"] + result["updated"] + result["approved"] >= 1
        assert result["approved"] >= 1
    finally:
        store.close()
