from __future__ import annotations

import csv
import io
import json
from datetime import timedelta

from complydrive.config import DISCLAIMER, reference_today
from complydrive.services.compliance_score import compute_compliance_score
from complydrive.services.reminders import list_reminders
from complydrive.store.compliance_store import ComplianceStore


def build_weekly_digest(store: ComplianceStore) -> dict:
    today = store.today or reference_today()
    score = compute_compliance_score(store)
    overdue = store.overdue_documents()
    due_soon = store.due_soon_documents()
    reminders = list_reminders(store.session, store.school_id)
    queued = [r for r in reminders if r.status == "queued"]
    sent = [r for r in reminders if r.status.startswith("sent")]

    high_risk = [
        {"driver_id": d.driver_id, "name": d.full_name, "risk_band": d.risk_band, "risk_score": d.risk_score}
        for d in store.list_drivers()
        if (d.risk_band or "").lower() == "high"
    ]

    return {
        "school_id": store.school_id,
        "period_start": (today - timedelta(days=7)).isoformat(),
        "period_end": today.isoformat(),
        "compliance_score": score,
        "overdue": [
            {
                "entity_id": d.entity_id,
                "doc_type": d.doc_type,
                "expiry_date": d.expiry_date,
                "days_until_expiry": d.days_until_expiry,
            }
            for d in overdue
        ],
        "due_soon": [
            {
                "entity_id": d.entity_id,
                "doc_type": d.doc_type,
                "expiry_date": d.expiry_date,
                "days_until_expiry": d.days_until_expiry,
            }
            for d in due_soon
        ],
        "high_risk_drivers": high_risk,
        "reminders": {"queued": len(queued), "sent": len(sent)},
        "action_items": _action_items(score, overdue, due_soon, high_risk),
        "disclaimer": DISCLAIMER,
    }


def _action_items(score: dict, overdue, due_soon, high_risk) -> list[str]:
    items: list[str] = []
    if overdue:
        items.append(f"Clear {len(overdue)} overdue document(s) immediately.")
    if due_soon:
        items.append(f"Book renewals for {len(due_soon)} due-soon item(s).")
    if high_risk:
        items.append(f"Outreach to {len(high_risk)} high-risk driver(s) this week.")
    if score["band"] == "healthy" and not items:
        items.append("No urgent actions — continue baseline reminder cadence.")
    return items


def export_documents_csv(store: ComplianceStore) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=["entity_type", "entity_id", "doc_type", "expiry_date", "status", "days_until_expiry"],
    )
    writer.writeheader()
    for d in store.all_documents():
        writer.writerow(
            {
                "entity_type": d.entity_type,
                "entity_id": d.entity_id,
                "doc_type": d.doc_type,
                "expiry_date": d.expiry_date,
                "status": d.status,
                "days_until_expiry": d.days_until_expiry,
            }
        )
    return buf.getvalue()


def export_digest_json(store: ComplianceStore) -> str:
    return json.dumps(build_weekly_digest(store), indent=2)
