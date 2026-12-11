"""Closed tool loop for the school assistant.

The planner may name only the tools in this file. Fee and insurance tools
run only when the question is explicitly a sample request.
"""

from __future__ import annotations

import re

from complydrive.agents.tools import (
    ToolResult,
    is_fee_question,
    is_official_topic,
    is_sample_request,
    tool_dashboard,
    tool_get_driver,
    tool_get_due_soon,
    tool_get_fees,
    tool_get_insurance,
    tool_get_overdue,
    tool_official_answer,
)
from complydrive.store.compliance_store import ComplianceStore

OPERATIONAL_TOOLS = frozenset(
    {"get_overdue", "get_due_soon", "get_driver", "official_knowledge", "dashboard", "help"}
)
SAMPLE_TOOLS = frozenset({"get_fees", "get_insurance"})


def allowed_tools(question: str) -> frozenset[str]:
    if is_sample_request(question):
        return OPERATIONAL_TOOLS | SAMPLE_TOOLS
    return OPERATIONAL_TOOLS


def plan_calls(question: str) -> list[tuple[str, dict]]:
    q = question.lower().strip()
    calls: list[tuple[str, dict]] = []
    if "overdue" in q:
        calls.append(("get_overdue", {}))
    if "due soon" in q or "due_soon" in q:
        calls.append(("get_due_soon", {}))
    if match := re.search(r"\b(drv\d{3})\b", q):
        calls.append(("get_driver", {"driver_id": match.group(1)}))

    if is_sample_request(question):
        if "insurance" in q:
            calls.append(("get_insurance", {}))
        if is_fee_question(question) or "fee" in q or not calls:
            calls.append(("get_fees", {}))
        return calls

    if is_official_topic(question):
        calls.append(("official_knowledge", {}))
        return calls

    if not calls:
        calls.append(("dashboard", {}))
        calls.append(("help", {}))
    return calls


def dispatch(name: str, store: ComplianceStore, question: str, args: dict | None = None) -> ToolResult:
    args = args or {}
    if name not in allowed_tools(question):
        return ToolResult(
            name,
            "That tool is not available for this question.",
            [],
            grounded=False,
            refused=True,
        )
    if name == "get_overdue":
        return tool_get_overdue(store)
    if name == "get_due_soon":
        return tool_get_due_soon(store)
    if name == "get_driver":
        return tool_get_driver(store, str(args.get("driver_id", "")))
    if name == "official_knowledge":
        return tool_official_answer(store, question)
    if name == "dashboard":
        return tool_dashboard(store)
    if name == "help":
        return ToolResult(
            "help",
            "Ask about overdue items, a driver id such as drv004, or an official topic "
            "(licence, insurance, fees, NRSA, DVLA). Official answers wait for a reviewed live extract.",
            [],
        )
    if name == "get_fees":
        return tool_get_fees(store)
    if name == "get_insurance":
        return tool_get_insurance(store)
    return ToolResult(name, "Unknown tool.", [], grounded=False, refused=True)


def _execute(question: str, store: ComplianceStore) -> list[ToolResult]:
    return [dispatch(name, store, question, args) for name, args in plan_calls(question)]


def run_tool_loop(question: str, store: ComplianceStore) -> list[ToolResult]:
    """Run the planned tools. A LangGraph node is used only when that package is installed."""
    try:
        from langgraph.graph import END, StateGraph
    except ImportError:
        return _execute(question, store)

    def node(state: dict) -> dict:
        state["results"] = _execute(state["question"], state["store"])
        return state

    try:
        graph = StateGraph(dict)
        graph.add_node("tools", node)
        graph.set_entry_point("tools")
        graph.add_edge("tools", END)
        result = graph.compile().invoke({"question": question, "store": store, "results": []})
        return list(result["results"])
    except Exception:
        return _execute(question, store)
