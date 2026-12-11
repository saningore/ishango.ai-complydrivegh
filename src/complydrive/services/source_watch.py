"""Weekly read of allowlisted official pages.

A changed page stays pending until a person approves it. News sites are left out.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.config import SUPER_EMAIL, reference_today
from complydrive.db.models import KnowledgeDocument, SourceFetch
from complydrive.db.session import get_session_factory
from complydrive.knowledge.fetch import FetchResult, fetch_source
from complydrive.knowledge.ingest import _apply_common, load_source_registry
from complydrive.services.messaging import queue_email
from complydrive.services.ops_runs import PLATFORM_SCHOOL, write_ops_run
from complydrive.utils.time import utc_now

Fetcher = Callable[..., FetchResult]


def official_sources() -> list[dict]:
    return [src for src in load_source_registry() if src.get("authority") == "official"]


def _watch_one(
    session: Session,
    source: dict,
    *,
    fetcher: Fetcher,
    attempts: int,
    notify_email: str,
) -> dict:
    name = str(source.get("source_name") or source.get("doc_key") or "source")
    last: FetchResult | None = None
    for attempt in range(1, attempts + 1):
        last = fetcher(source)
        session.add(
            SourceFetch(
                source_name=name,
                requested_url=last.requested_url,
                final_url=last.final_url,
                http_status=last.http_status,
                content_hash=last.content_hash,
                quality_ok=last.quality_ok,
                notes=f"attempt {attempt}: {last.notes}",
                fetched_at=utc_now(),
            )
        )
        if last.quality_ok and last.text:
            break
    session.flush()
    if last is None or not last.quality_ok or not last.text:
        note = last.notes if last else "no response"
        return {"source": name, "status": "failed", "notified": False, "detail": note}

    doc_key = f"{source['doc_key']}__live"
    existing = session.scalar(select(KnowledgeDocument).where(KnowledgeDocument.doc_key == doc_key))
    same_text = existing is not None and existing.content_hash == last.content_hash and existing.body == last.text
    if same_text and existing is not None and existing.status == "approved":
        return {"source": name, "status": "unchanged", "notified": False, "detail": "approved text unchanged"}
    if same_text and existing is not None and existing.status == "pending_review":
        return {"source": name, "status": "pending", "notified": False, "detail": "already waiting for review"}

    authority = "official"
    payload = {**source, "url": last.final_url or source.get("url")}
    if existing is None:
        existing = KnowledgeDocument(
            doc_key=doc_key,
            source_name=source.get("source_name", name),
            source_url=last.final_url or source.get("url", ""),
            title=f"{source.get('title') or name} (live extract)",
            body=last.text,
            category=source.get("category", "general"),
            status="pending_review",
            fetched_at=utc_now(),
            authority=authority,
            fetch_status="live",
            quality_ok=True,
            quality_notes=last.notes,
            content_hash=last.content_hash,
            stale_after_days=int(source.get("stale_after_days") or 180),
            claim_types=",".join(source.get("claim_types") or []),
        )
        session.add(existing)
    else:
        _apply_common(
            existing,
            payload,
            last.text,
            authority=authority,
            fetch_status="live",
            quality_ok=True,
            notes=last.notes,
        )
        existing.status = "pending_review"
        existing.reviewed_at = None
        existing.reviewed_by = None
    subject = f"ComplyDrive: {name} page changed"
    body = (
        f"{name} returned new text for {doc_key}. "
        "It is waiting for review and is not approved. "
        "The assistant will not quote it until you approve it."
    )
    queue_email(session, "platform", notify_email, subject, body)
    session.flush()
    return {"source": name, "status": "pending", "notified": True, "detail": "stored for review"}


def watch_official_sources(
    *,
    sources: list[dict] | None = None,
    fetcher: Fetcher = fetch_source,
    attempts: int = 3,
    today: date | None = None,
    notify_email: str | None = None,
) -> dict:
    today = today or reference_today()
    email = notify_email or SUPER_EMAIL
    chosen = sources if sources is not None else official_sources()
    results: list[dict] = []
    for source in chosen:
        session = get_session_factory()()
        try:
            results.append(_watch_one(session, source, fetcher=fetcher, attempts=attempts, notify_email=email))
            session.commit()
        except Exception as exc:
            session.rollback()
            results.append(
                {
                    "source": str(source.get("source_name") or source.get("doc_key")),
                    "status": "failed",
                    "notified": False,
                    "detail": f"{exc.__class__.__name__}: {exc}",
                }
            )
        finally:
            session.close()

    failed = [row for row in results if row["status"] == "failed"]
    pending = [row for row in results if row["status"] == "pending" and row["notified"]]
    status = "failed" if failed else "success"
    detail = (
        f"{len(results) - len(failed)} page(s) read, {len(pending)} waiting for review, {len(failed)} failed."
    )
    if failed:
        detail = detail + " Failed: " + ", ".join(row["source"] for row in failed) + "."
    log = get_session_factory()()
    try:
        write_ops_run(
            log,
            school_id=PLATFORM_SCHOOL,
            flow_name="source_watch",
            ran_on=today,
            status=status,
            detail=detail,
        )
        log.commit()
    finally:
        log.close()
    return {"status": status, "detail": detail, "results": results}
