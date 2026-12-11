"""Copy exact sentences out of an approved official document. Do not rewrite them."""

from __future__ import annotations

import re

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from complydrive.db.models import KnowledgeDocument, OfficialClaim
from complydrive.knowledge.authority import AMOUNT_RE, citation_block


def _sentences(body: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", body)
    return [p.strip() for p in parts if len(p.strip()) >= 40]


def replace_claims(session: Session, doc: KnowledgeDocument) -> int:
    session.execute(delete(OfficialClaim).where(OfficialClaim.doc_key == doc.doc_key))
    ok, _reason = citation_block(doc)
    if not ok:
        session.flush()
        return 0
    created = 0
    for sentence in _sentences(doc.body):
        amounts = AMOUNT_RE.findall(sentence)
        if amounts:
            claim_type = "fee"
            amount_text = amounts[0]
        elif re.search(r"\b(act|regulation|section|l\.i\.)\b", sentence, re.I):
            claim_type = "law"
            amount_text = ""
        else:
            claim_type = "procedure"
            amount_text = ""
        if sentence not in doc.body:
            continue
        session.add(
            OfficialClaim(
                doc_key=doc.doc_key,
                claim_type=claim_type,
                quote=sentence,
                amount_text=amount_text,
                source_url=doc.source_url,
                status="approved",
            )
        )
        created += 1
    session.flush()
    return created


def fee_amount_conflicts(session: Session) -> list[dict]:
    """Two approved official fee quotes that name different amounts."""
    rows = list(
        session.scalars(
            select(OfficialClaim).where(OfficialClaim.claim_type == "fee", OfficialClaim.status == "approved")
        ).all()
    )
    by_doc: dict[str, set[str]] = {}
    quotes: dict[str, list[str]] = {}
    for row in rows:
        key = row.amount_text.upper().replace(" ", "")
        by_doc.setdefault(row.doc_key, set()).add(key)
        quotes.setdefault(row.doc_key, []).append(row.quote)
    amounts = {amount for group in by_doc.values() for amount in group if amount}
    if len(amounts) < 2:
        return []
    return [
        {"doc_key": doc_key, "amounts": sorted(group), "quotes": quotes.get(doc_key, [])[:2]}
        for doc_key, group in by_doc.items()
    ]
