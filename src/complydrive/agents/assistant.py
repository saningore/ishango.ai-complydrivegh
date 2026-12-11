"""Compliance assistant.

School records answer operational questions. Fees, laws, and official steps
are quoted from human-approved live extracts or refused. A language model
may rephrase and may not introduce an amount that is not in those extracts.
"""

from __future__ import annotations

import os

from complydrive.agents.loop import run_tool_loop
from complydrive.config import DISCLAIMER
from complydrive.domain.models import AssistantAnswer
from complydrive.knowledge.authority import amounts_in
from complydrive.store.compliance_store import ComplianceStore


def _guard_amounts(answer: str, evidence: str) -> str:
    extra = amounts_in(answer) - amounts_in(evidence)
    if not extra:
        return answer
    return (
        "I will not state an amount that is not printed in an approved official extract or an explicitly "
        "labelled sample file."
    )


def answer_question(question: str, store: ComplianceStore | None = None) -> AssistantAnswer:
    store = store or ComplianceStore()
    tool_results = run_tool_loop(question, store)
    evidence = "\n".join(t.content for t in tool_results)
    parts = [t.content for t in tool_results if t.content]
    sources: list[str] = []
    citations: list[dict] = []
    for tool in tool_results:
        for source in tool.sources:
            if source not in sources:
                sources.append(source)
        citations.extend(tool.citations)
    answer = "\n\n".join(parts)
    if sources:
        answer += "\n\nSources: " + "; ".join(sources[:8]) + "."
    answer = _guard_amounts(answer, evidence + "\n" + " ".join(c.get("quote", "") for c in citations))
    grounded = any(t.grounded for t in tool_results) and not any(t.refused for t in tool_results)
    refused = any(t.refused for t in tool_results)
    base = AssistantAnswer(
        question=question,
        answer=answer,
        sources=sources,
        disclaimer=DISCLAIMER,
        grounded=grounded,
        refused=refused,
        citations=citations,
    )
    if os.environ.get("GEMINI_API_KEY") and grounded:
        try:
            polished = _gemini_polish(question, base)
            if amounts_in(polished.answer) - amounts_in(evidence):
                return base
            return polished
        except Exception:
            return base
    return base


def _gemini_polish(question: str, context: AssistantAnswer) -> AssistantAnswer:
    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_google_genai import ChatGoogleGenerativeAI

    llm = ChatGoogleGenerativeAI(model="gemini-2.0-flash", temperature=0.0)
    system = (
        "You are a Ghana driving-school compliance assistant. "
        "Use only the context provided. Do not add fees, laws, or steps that are not in the context. "
        "Keep every source URL. Include the disclaimer."
    )
    msg = llm.invoke(
        [
            SystemMessage(content=system),
            HumanMessage(content=f"Context:\n{context.answer}\n\nQuestion: {question}"),
        ]
    )
    text = msg.content if isinstance(msg.content, str) else str(msg.content)
    return AssistantAnswer(
        question=question,
        answer=text,
        sources=context.sources,
        disclaimer=DISCLAIMER,
        grounded=context.grounded,
        refused=context.refused,
        citations=context.citations,
    )
