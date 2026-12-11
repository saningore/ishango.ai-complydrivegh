"""Retrieve quotes from documents that passed the citation gate."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.db.models import KnowledgeDocument
from complydrive.knowledge.authority import citation_block


@dataclass
class RetrievedChunk:
    doc_key: str
    title: str
    source_url: str
    source_name: str
    excerpt: str
    score: float
    reviewed_by: str = ""
    content_hash: str = ""


def _tokenize(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 2}


def _chunks(body: str, size: int = 650) -> list[str]:
    text = (body or "").strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    pieces: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        pieces.append(text[start:end])
        if end == len(text):
            break
        start = max(end - 80, start + 1)
    return pieces


def list_citable(session: Session, today: date | None = None) -> list[KnowledgeDocument]:
    docs = list(session.scalars(select(KnowledgeDocument)).all())
    return [doc for doc in docs if citation_block(doc, today)[0]]


def retrieve_knowledge(
    session: Session,
    query: str,
    *,
    top_k: int = 3,
    today: date | None = None,
) -> list[RetrievedChunk]:
    """TF-IDF over citation-gated documents. The excerpt is a substring of the stored text."""
    docs = list_citable(session, today)
    exact = [(doc, chunk) for doc in docs for chunk in _chunks(doc.body) if chunk in doc.body]
    if not exact or not query.strip():
        return []

    q_tokens = _tokenize(query)
    corpus = [query] + [chunk for _, chunk in exact]
    try:
        matrix = TfidfVectorizer(stop_words="english").fit_transform(corpus)
    except ValueError:
        return []
    sims = cosine_similarity(matrix[0:1], matrix[1:]).flatten()
    ranked: list[RetrievedChunk] = []
    for (doc, chunk), score in zip(exact, sims, strict=True):
        overlap = q_tokens & _tokenize(chunk)
        if float(score) < 0.05 or len(overlap) < 1:
            continue
        ranked.append(
            RetrievedChunk(
                doc_key=doc.doc_key,
                title=doc.title,
                source_url=doc.source_url,
                source_name=doc.source_name,
                excerpt=chunk[:700],
                score=float(score),
                reviewed_by=doc.reviewed_by or "",
                content_hash=doc.content_hash,
            )
        )
    ranked.sort(key=lambda c: c.score, reverse=True)
    return ranked[:top_k]


def explain_official_gap(session: Session, query: str, today: date | None = None) -> str:
    """Why a question cannot be answered from the official corpus."""
    q_tokens = _tokenize(query)
    docs = list(session.scalars(select(KnowledgeDocument)).all())
    pending_live = []
    stale_or_broken = []
    samples = []
    for doc in docs:
        blob = f"{doc.title} {doc.body}"
        if q_tokens and not (q_tokens & _tokenize(blob)):
            continue
        ok, reason = citation_block(doc, today)
        if ok:
            continue
        if doc.authority == "official" and doc.fetch_status == "live" and doc.status == "pending_review":
            pending_live.append(doc)
        elif doc.authority == "official" and doc.fetch_status == "live":
            stale_or_broken.append((doc, reason))
        elif doc.authority in {"fixture", "sample", "news"}:
            samples.append(doc)
    if pending_live:
        names = ", ".join(sorted({d.source_name for d in pending_live}))
        return (
            f"A live extract from {names} is waiting for human review. "
            "It cannot be cited until a reviewer approves that exact text."
        )
    if stale_or_broken:
        _doc, reason = stale_or_broken[0]
        return f"An official extract is on file, but it cannot be cited: {reason}."
    if samples:
        return (
            "Only a curated sample or a news alert mentions this. "
            "Samples and news are not official sources."
        )
    return "No allowlisted official page in the corpus covers this."
