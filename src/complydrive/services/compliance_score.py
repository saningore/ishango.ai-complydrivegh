from __future__ import annotations

from complydrive.store.compliance_store import ComplianceStore


def compute_compliance_score(store: ComplianceStore) -> dict:
    """
    School health index 0–100.
    Starts at 100; overdue docs heavily penalized, due-soon moderately, high-risk drivers lightly.
    """
    docs = store.all_documents()
    total = max(1, len(docs))
    overdue = sum(1 for d in docs if d.status == "OVERDUE")
    due_soon = sum(1 for d in docs if d.status == "DUE_SOON")
    ok = sum(1 for d in docs if d.status == "OK")

    high_risk = 0
    for driver in store.list_drivers():
        if (driver.risk_band or "").lower() == "high":
            high_risk += 1

    score = 100.0
    score -= (overdue / total) * 70.0
    score -= (due_soon / total) * 20.0
    score -= min(10.0, high_risk * 2.0)
    score = max(0.0, min(100.0, round(score, 1)))

    if score >= 85:
        band = "healthy"
    elif score >= 60:
        band = "watch"
    else:
        band = "critical"

    return {
        "school_id": store.school_id,
        "score": score,
        "band": band,
        "overdue_count": overdue,
        "due_soon_count": due_soon,
        "ok_count": ok,
        "high_risk_drivers": high_risk,
        "total_documents": total,
        "recommendation": _recommendation(band, overdue, due_soon),
    }


def _recommendation(band: str, overdue: int, due_soon: int) -> str:
    if band == "critical":
        return f"Prioritise clearing {overdue} overdue document(s) before new enrolments."
    if band == "watch":
        return f"Schedule renewals for {due_soon} due-soon item(s) this week."
    return "Compliance posture is healthy — keep baseline reminders running."
