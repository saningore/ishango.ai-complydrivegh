from __future__ import annotations

import json
import re
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.config import DATA_KNOWLEDGE
from complydrive.db.models import KnowledgeDocument, SourceFetch
from complydrive.knowledge.authority import content_hash
from complydrive.knowledge.fetch import fetch_source
from complydrive.utils.time import utc_now


def _clean_text(raw: str) -> str:
    text = raw.replace("\r\n", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def load_source_registry(knowledge_dir: Path | None = None) -> list[dict]:
    knowledge_dir = knowledge_dir or DATA_KNOWLEDGE
    return json.loads((knowledge_dir / "sources.json").read_text(encoding="utf-8"))


def _apply_common(
    doc: KnowledgeDocument,
    src: dict,
    body: str,
    *,
    authority: str,
    fetch_status: str,
    quality_ok: bool,
    notes: str,
) -> None:
    doc.title = src.get("title") or doc.title
    doc.source_url = src.get("url") or doc.source_url
    doc.source_name = src.get("source_name") or doc.source_name
    doc.category = src.get("category") or doc.category
    doc.body = body
    doc.authority = authority
    doc.fetch_status = fetch_status
    doc.quality_ok = quality_ok
    doc.quality_notes = notes
    doc.content_hash = content_hash(body) if body else ""
    doc.stale_after_days = int(src.get("stale_after_days") or 180)
    doc.claim_types = ",".join(src.get("claim_types") or [])
    doc.fetched_at = utc_now()
    doc.version = (doc.version or 0) + 1


def ingest_fixture_sources(
    session: Session,
    *,
    knowledge_dir: Path | None = None,
    auto_approve: bool = False,
) -> dict:
    """Load curated fixtures as samples. Approval does not make them official."""
    knowledge_dir = knowledge_dir or DATA_KNOWLEDGE
    sources = load_source_registry(knowledge_dir)
    created = updated = 0
    for src in sources:
        fixture = src.get("fixture")
        if not fixture:
            continue
        fixture_path = knowledge_dir / fixture
        if not fixture_path.exists():
            continue
        body = _clean_text(fixture_path.read_text(encoding="utf-8"))
        doc_key = src["doc_key"]
        existing = session.scalar(select(KnowledgeDocument).where(KnowledgeDocument.doc_key == doc_key))
        status = "approved" if auto_approve else "pending_review"
        if existing:
            changed = existing.body != body
            if changed:
                _apply_common(
                    existing,
                    src,
                    body,
                    authority="fixture",
                    fetch_status="fixture",
                    quality_ok=False,
                    notes="Curated sample. Not a live official extract.",
                )
                existing.status = status
                existing.reviewed_at = utc_now() if auto_approve else None
                existing.reviewed_by = "ingest_sample" if auto_approve else None
            elif auto_approve and existing.status != "approved":
                existing.status = "approved"
                existing.reviewed_at = utc_now()
                existing.reviewed_by = "ingest_sample"
            updated += 1
            continue
        session.add(
            KnowledgeDocument(
                doc_key=doc_key,
                source_name=src["source_name"],
                source_url=src["url"],
                title=src["title"],
                body=body,
                category=src["category"],
                status=status,
                fetched_at=utc_now(),
                reviewed_at=utc_now() if auto_approve else None,
                reviewed_by="ingest_sample" if auto_approve else None,
                authority="fixture",
                fetch_status="fixture",
                quality_ok=False,
                quality_notes="Curated sample. Not a live official extract.",
                content_hash=content_hash(body),
                stale_after_days=int(src.get("stale_after_days") or 180),
                claim_types=",".join(src.get("claim_types") or []),
            )
        )
        created += 1
    session.flush()
    return {"created": created, "updated": updated, "sources": len(sources)}


def ingest_live_sources(session: Session, *, knowledge_dir: Path | None = None) -> dict:
    """Fetch allowlisted pages into pending_review. Never auto-approves them."""
    knowledge_dir = knowledge_dir or DATA_KNOWLEDGE
    sources = [s for s in load_source_registry(knowledge_dir) if s.get("authority") in {"official", "news"}]
    fetched = failed = 0
    for src in sources:
        result = fetch_source(src)
        session.add(
            SourceFetch(
                source_name=src.get("source_name", ""),
                requested_url=result.requested_url,
                final_url=result.final_url,
                http_status=result.http_status,
                content_hash=result.content_hash,
                quality_ok=result.quality_ok,
                notes=result.notes,
            )
        )
        if not result.quality_ok or not result.text:
            failed += 1
            continue
        doc_key = f"{src['doc_key']}__live"
        authority = "official" if src.get("authority") == "official" else "news"
        existing = session.scalar(select(KnowledgeDocument).where(KnowledgeDocument.doc_key == doc_key))
        if existing and existing.body == result.text and existing.status == "approved":
            fetched += 1
            continue
        if existing:
            _apply_common(
                existing,
                {**src, "url": result.final_url or src["url"]},
                result.text,
                authority=authority,
                fetch_status="live",
                quality_ok=True,
                notes=result.notes,
            )
            existing.status = "pending_review"
            existing.reviewed_at = None
            existing.reviewed_by = None
        else:
            session.add(
                KnowledgeDocument(
                    doc_key=doc_key,
                    source_name=src["source_name"],
                    source_url=result.final_url or src["url"],
                    title=f"{src['title']} (live extract)",
                    body=result.text,
                    category=src.get("category", "general"),
                    status="pending_review",
                    fetched_at=utc_now(),
                    authority=authority,
                    fetch_status="live",
                    quality_ok=True,
                    quality_notes=result.notes,
                    content_hash=result.content_hash,
                    stale_after_days=int(src.get("stale_after_days") or 180),
                    claim_types=",".join(src.get("claim_types") or []),
                )
            )
        fetched += 1
    session.flush()
    return {"live_accepted": fetched, "live_rejected": failed}


def run_knowledge_pipeline(
    session: Session,
    auto_approve: bool = False,
    *,
    fetch_live: bool = False,
) -> dict:
    """Load fixtures, and optionally fetch official and news pages into the review queue."""
    result = ingest_fixture_sources(session, auto_approve=auto_approve)
    if fetch_live:
        result.update(ingest_live_sources(session))
    pending = session.scalars(
        select(KnowledgeDocument).where(KnowledgeDocument.status == "pending_review")
    ).all()
    approved = session.scalars(
        select(KnowledgeDocument).where(KnowledgeDocument.status == "approved")
    ).all()
    return {
        **result,
        "pending_review": len(pending),
        "approved": len(approved),
    }
