from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.db.models import KnowledgeDocument
from complydrive.knowledge.authority import OFFICIAL_HOSTS, citation_block, content_hash, host_of
from complydrive.knowledge.claims import replace_claims
from complydrive.utils.time import utc_now


def list_pending(session: Session) -> list[KnowledgeDocument]:
    return list(
        session.scalars(
            select(KnowledgeDocument)
            .where(KnowledgeDocument.status == "pending_review")
            .order_by(KnowledgeDocument.fetched_at.desc())
        ).all()
    )


def list_approved(session: Session) -> list[KnowledgeDocument]:
    return list(
        session.scalars(
            select(KnowledgeDocument)
            .where(KnowledgeDocument.status == "approved")
            .order_by(KnowledgeDocument.title)
        ).all()
    )


def review_document(
    session: Session,
    doc_key: str,
    *,
    approve: bool,
    reviewer: str = "admin",
) -> KnowledgeDocument:
    """Approve or reject a document.

    Approving a fixture, sample, or news alert records the review and still
    leaves it uncitable. Approving an official live extract requires the
    quality check, the integrity hash, and an allowlisted host.
    """
    doc = session.scalar(select(KnowledgeDocument).where(KnowledgeDocument.doc_key == doc_key))
    if not doc:
        raise KeyError(f"Unknown knowledge doc: {doc_key}")
    if not approve:
        doc.status = "rejected"
        doc.reviewed_at = utc_now()
        doc.reviewed_by = reviewer
        replace_claims(session, doc)
        session.flush()
        return doc

    if doc.authority == "official" and doc.fetch_status == "live":
        if not doc.quality_ok:
            raise ValueError("This live extract failed the quality check and cannot be approved.")
        if host_of(doc.source_url) not in OFFICIAL_HOSTS:
            raise ValueError("Official approval requires an allowlisted government or regulator host.")
        if doc.content_hash != content_hash(doc.body):
            raise ValueError("Integrity hash does not match the stored text. Fetch the page again.")
        doc.status = "approved"
        doc.reviewed_at = utc_now()
        doc.reviewed_by = reviewer
        session.flush()
        ok, reason = citation_block(doc)
        if not ok:
            doc.status = "pending_review"
            session.flush()
            raise ValueError(f"Approval did not pass the citation gate: {reason}")
        replace_claims(session, doc)
        return doc

    doc.status = "approved"
    doc.reviewed_at = utc_now()
    doc.reviewed_by = reviewer
    session.flush()
    replace_claims(session, doc)
    return doc
