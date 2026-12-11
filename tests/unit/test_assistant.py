from complydrive.agents.assistant import answer_question
from complydrive.knowledge.ingest import run_knowledge_pipeline
from complydrive.store.compliance_store import ComplianceStore


def test_assistant_overdue_question(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        ans = answer_question("What is overdue?", store)
        assert "overdue" in ans.answer.lower()
        assert ans.disclaimer
        assert ans.sources
    finally:
        store.close()


def test_assistant_driver_question(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        ans = answer_question("Status for drv004", store)
        assert "Abena" in ans.answer or "drv004" in ans.answer
    finally:
        store.close()


def test_assistant_refuses_fixture_as_official(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        run_knowledge_pipeline(store.session, auto_approve=True)
        store.session.commit()
        ans = answer_question("How do I renew a DVLA licence?", store)
        assert ans.refused is True
        assert ans.grounded is False
        assert "will not state" in ans.answer.lower()
        assert not any("dvla.gov.gh" == s for s in ans.sources)
    finally:
        store.close()
