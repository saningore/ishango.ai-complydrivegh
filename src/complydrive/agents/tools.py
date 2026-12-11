from __future__ import annotations

from dataclasses import dataclass, field

from complydrive.knowledge.authority import amounts_in
from complydrive.knowledge.retrieval import RetrievedChunk, explain_official_gap, retrieve_knowledge
from complydrive.store.compliance_store import ComplianceStore

OFFICIAL_MARKERS = (
    "fee",
    "fees",
    "cost",
    "price",
    "premium",
    "charge",
    "law",
    "act",
    "legal",
    "regulation",
    "fine",
    "penalty",
    "licence",
    "license",
    "insurance",
    "roadworthy",
    "nrsa",
    "dvla",
    "customs",
    "nic",
    "mttd",
    "gra",
)
FEE_MARKERS = ("fee", "fees", "cost", "price", "premium", "charge", "ghs", "gh₵")


@dataclass
class ToolResult:
    name: str
    content: str
    sources: list[str]
    citations: list[dict] = field(default_factory=list)
    grounded: bool = False
    refused: bool = False


def is_official_topic(question: str) -> bool:
    q = question.lower()
    return any(marker in q for marker in OFFICIAL_MARKERS)


def is_fee_question(question: str) -> bool:
    q = question.lower()
    return any(marker in q for marker in FEE_MARKERS)


def is_sample_request(question: str) -> bool:
    q = question.lower()
    return "sample" in q or "indicative" in q


def tool_get_overdue(store: ComplianceStore) -> ToolResult:
    items = store.overdue_documents()
    names = ", ".join(f"{d.entity_id} ({d.doc_type})" for d in items[:15]) or "none"
    return ToolResult(
        name="get_overdue",
        content=f"Overdue items in this school's records: {names}. Total overdue: {len(items)}.",
        sources=["school compliance records"],
        grounded=True,
    )


def tool_get_due_soon(store: ComplianceStore) -> ToolResult:
    items = store.due_soon_documents()
    return ToolResult(
        name="get_due_soon",
        content=f"Documents due within 30 days in this school's records: {len(items)}.",
        sources=["school compliance records"],
        grounded=True,
    )


def tool_get_driver(store: ComplianceStore, driver_id: str) -> ToolResult:
    driver = store.get_driver(driver_id)
    if not driver:
        return ToolResult("get_driver", f"No driver found for id {driver_id}.", [], refused=True)
    statuses = ", ".join(f"{d.doc_type}={d.status}" for d in driver.documents)
    risk = ""
    if driver.risk_band:
        risk = (
            f" Calendar priority={driver.risk_band} ({driver.risk_score:.2f})."
            if driver.risk_score is not None
            else f" Calendar priority={driver.risk_band}."
        )
    return ToolResult(
        name="get_driver",
        content=f"{driver.full_name}: {statuses}.{risk}",
        sources=[f"school records/{driver_id}"],
        grounded=True,
    )


def tool_get_procedure(store: ComplianceStore, doc_type: str = "LICENCE") -> ToolResult:
    card = store.procedure_card(doc_type)
    if not card:
        return ToolResult("get_procedure", f"Procedure card not found for {doc_type}.", [], refused=True)
    return ToolResult(
        name="get_procedure",
        content=(
            "Curated sample steps, not a live official page. "
            f"{card.title}: " + " → ".join(card.steps[:4])
        ),
        sources=[f"reference/procedures.json#{doc_type}"],
        grounded=False,
    )


def tool_get_fees(store: ComplianceStore) -> ToolResult:
    fees = store.sample_fees()
    answer = "Sample figures from a local file, not an official DVLA or NIC schedule. " + "; ".join(
        f"{f.label} GH₵{f.amount_ghs_min}-{f.amount_ghs_max}" for f in fees
    )
    return ToolResult("get_fees", answer, ["reference/fee_samples.json"], grounded=False)


def tool_get_insurance(store: ComplianceStore) -> ToolResult:
    rows = store.insurance_comparison()
    answer = "Sample insurance figures from a local file, not an official NIC schedule. " + "; ".join(
        f"{r.provider_sample} ~GH₵{r.indicative_premium_ghs}" for r in rows[:3]
    )
    return ToolResult("get_insurance", answer, ["reference/insurance_comparison_sample.json"], grounded=False)


def tool_official_answer(store: ComplianceStore, question: str, top_k: int = 3) -> ToolResult:
    chunks = retrieve_knowledge(store.session, question, top_k=top_k)
    if is_fee_question(question) and len({amt for c in chunks for amt in amounts_in(c.excerpt)}) > 1:
        quotes = "\n\n".join(f"{c.source_name} ({c.source_url}): \"{c.excerpt}\"" for c in chunks)
        return ToolResult(
            name="official_knowledge",
            content=(
                "Approved official extracts disagree on the amount, so I will not state a single fee.\n\n" + quotes
            ),
            sources=[c.source_url for c in chunks],
            citations=[_citation(c) for c in chunks],
            grounded=False,
            refused=True,
        )
    if not chunks:
        gap = explain_official_gap(store.session, question)
        return ToolResult(
            name="official_knowledge",
            content=(
                f"{gap} I will not state an official fee, legal duty, or required step without a "
                "human-approved live extract from an allowlisted source."
            ),
            sources=[],
            grounded=False,
            refused=True,
        )
    lines = []
    for chunk in chunks:
        lines.append(
            f"{chunk.source_name} — {chunk.title}\n"
            f"Reviewed by {chunk.reviewed_by or 'unknown'} · {chunk.source_url}\n"
            f"\"{chunk.excerpt}\""
        )
    return ToolResult(
        name="official_knowledge",
        content="From the approved official extract:\n\n" + "\n\n".join(lines),
        sources=[c.source_url for c in chunks],
        citations=[_citation(c) for c in chunks],
        grounded=True,
        refused=False,
    )


def _citation(chunk: RetrievedChunk) -> dict:
    return {
        "doc_key": chunk.doc_key,
        "source_name": chunk.source_name,
        "source_url": chunk.source_url,
        "title": chunk.title,
        "quote": chunk.excerpt,
        "reviewed_by": chunk.reviewed_by,
        "content_hash": chunk.content_hash,
    }


def tool_dashboard(store: ComplianceStore) -> ToolResult:
    dash = store.dashboard()
    return ToolResult(
        name="dashboard",
        content=(
            f"School {dash.school_id}: {dash.overdue_count} overdue, "
            f"{dash.due_soon_count} due soon, {dash.ok_count} OK."
        ),
        sources=["school compliance records"],
        grounded=True,
    )


def format_rag_citations(chunks: list[RetrievedChunk]) -> list[str]:
    return [f"{c.doc_key} ({c.source_url})" for c in chunks]
