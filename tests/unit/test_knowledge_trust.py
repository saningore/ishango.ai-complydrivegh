from datetime import datetime

import pytest

from complydrive.agents.assistant import answer_question
from complydrive.db.models import KnowledgeDocument, OfficialClaim
from complydrive.knowledge.authority import citation_block, content_hash
from complydrive.knowledge.fetch import assess_text, fetch_source, html_to_text
from complydrive.knowledge.ingest import run_knowledge_pipeline
from complydrive.knowledge.review import review_document
from complydrive.store.compliance_store import ComplianceStore
from complydrive.utils.time import utc_now


def _add_official(session, *, doc_key: str, body: str, url: str = "https://dvla.gov.gh/services") -> None:
    session.add(
        KnowledgeDocument(
            doc_key=doc_key,
            source_name="DVLA",
            source_url=url,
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
    session.flush()


def test_fetch_rejects_host_outside_allowlist():
    result = fetch_source({"url": "https://evil.example/fees", "allowed_hosts": ["dvla.gov.gh"]})
    assert result.quality_ok is False
    assert "allowlist" in result.notes


def test_html_quality_gate():
    assert html_to_text("<script>secret</script><p>Licence renewal at DVLA.</p>") == "Licence renewal at DVLA."
    ok, notes = assess_text("short", ["licence"])
    assert ok is False
    assert "characters" in notes


def test_fixtures_are_not_citable(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        run_knowledge_pipeline(store.session, auto_approve=True)
        store.session.commit()
        docs = store.session.query(KnowledgeDocument).all()
        assert docs
        assert all(citation_block(doc)[0] is False for doc in docs)
        ans = answer_question("What is the official DVLA licence fee?", store)
        assert ans.refused is True
        assert "GH₵" not in ans.answer
    finally:
        store.close()


def test_approved_live_extract_is_quoted(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    body = (
        "Drivers renew a DVLA licence at the Driver and Vehicle Licensing Authority. "
        "The published licence fee on this page is GH₵125."
    )
    try:
        _add_official(store.session, doc_key="dvla-live-test", body=body)
        review_document(store.session, "dvla-live-test", approve=True, reviewer="ama")
        store.session.commit()
        assert citation_block(_doc(store, "dvla-live-test"))[0]
        claims = store.session.query(OfficialClaim).filter_by(doc_key="dvla-live-test").all()
        assert any("GH₵125" in c.quote for c in claims)
        ans = answer_question("What is the DVLA licence fee?", store)
        assert ans.grounded is True
        assert ans.refused is False
        assert "GH₵125" in ans.answer
        assert "https://dvla.gov.gh/services" in ans.answer
        assert ans.citations
    finally:
        store.close()


def _doc(store, doc_key):
    return store.session.query(KnowledgeDocument).filter_by(doc_key=doc_key).one()


def test_conflicting_fees_are_not_collapsed(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    first = (
        "Drivers renew a DVLA licence at the authority. The published licence fee on this page is GH₵125."
    )
    second = (
        "Drivers renew a DVLA licence at the authority. The published licence fee on this page is GH₵200."
    )
    try:
        _add_official(store.session, doc_key="fee-a", body=first, url="https://dvla.gov.gh/a")
        _add_official(store.session, doc_key="fee-b", body=second, url="https://dvla.gov.gh/b")
        review_document(store.session, "fee-a", approve=True, reviewer="ama")
        review_document(store.session, "fee-b", approve=True, reviewer="ama")
        store.session.commit()
        ans = answer_question("What is the DVLA licence fee?", store)
        assert ans.refused is True
        assert "disagree" in ans.answer.lower()
        assert "GH₵125" in ans.answer and "GH₵200" in ans.answer
    finally:
        store.close()


def test_news_is_not_a_legal_source(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    body = "Graphic reports that the DVLA licence law changed yesterday for every driving school in Ghana."
    try:
        store.session.add(
            KnowledgeDocument(
                doc_key="news-live",
                source_name="Graphic Online",
                source_url="https://www.graphic.com.gh/story",
                title="Graphic alert",
                body=body,
                category="NEWS",
                status="approved",
                fetched_at=utc_now(),
                reviewed_at=utc_now(),
                reviewed_by="editor",
                authority="news",
                fetch_status="live",
                quality_ok=True,
                content_hash=content_hash(body),
            )
        )
        store.session.commit()
        ans = answer_question("What DVLA licence law changed?", store)
        assert ans.refused is True
        assert "news" in ans.answer.lower()
    finally:
        store.close()


def test_stale_official_extract_is_blocked(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    body = "Drivers renew a DVLA licence at the authority. The published licence fee on this page is GH₵125."
    try:
        _add_official(store.session, doc_key="stale-fee", body=body)
        doc = store.session.query(KnowledgeDocument).filter_by(doc_key="stale-fee").one()
        doc.fetched_at = datetime(2020, 1, 1)
        doc.status = "approved"
        doc.reviewed_by = "ama"
        doc.reviewed_at = datetime(2020, 1, 1)
        store.session.commit()
        assert citation_block(doc)[0] is False
        ans = answer_question("What is the DVLA licence fee?", store)
        assert ans.refused is True
        assert "GH₵125" not in ans.answer
    finally:
        store.close()


def test_review_rejects_bad_hash(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    body = "Drivers renew a DVLA licence at the authority and pay the published licence fee of GH₵125 today."
    try:
        _add_official(store.session, doc_key="bad-hash", body=body)
        doc = store.session.query(KnowledgeDocument).filter_by(doc_key="bad-hash").one()
        doc.content_hash = "0" * 64
        store.session.commit()
        with pytest.raises(ValueError):
            review_document(store.session, "bad-hash", approve=True, reviewer="ama")
    finally:
        store.close()
