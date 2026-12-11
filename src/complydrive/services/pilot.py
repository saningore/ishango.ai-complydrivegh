from __future__ import annotations

from datetime import timedelta

from complydrive.config import DUE_SOON_DAYS, DISCLAIMER, REMINDER_OFFSET_DAYS
from complydrive.domain.status import urgency_rank
from complydrive.ml.policy import gate_status
from complydrive.services.reminders import list_reminders, reminder_targets_for_days
from complydrive.store.compliance_store import ComplianceStore


def upcoming_calendar(store: ComplianceStore, *, horizon_days: int = 90) -> dict:
    """Sorted expiry timeline for the licence/vehicle pilot (next N days + overdue)."""
    docs = store.all_documents()
    horizon = max(1, horizon_days)
    items = []
    for d in docs:
        if d.days_until_expiry > horizon:
            continue
        items.append(
            {
                "entity_type": d.entity_type,
                "entity_id": d.entity_id,
                "doc_type": d.doc_type,
                "expiry_date": d.expiry_date,
                "days_until_expiry": d.days_until_expiry,
                "status": d.status,
                "urgency": urgency_rank(d.status),
            }
        )
    items.sort(key=lambda x: (x["urgency"], x["days_until_expiry"], x["expiry_date"]))
    return {
        "school_id": store.school_id,
        "today": store.today.isoformat(),
        "horizon_days": horizon,
        "count": len(items),
        "items": items,
        "disclaimer": DISCLAIMER,
    }


def pilot_board(store: ComplianceStore) -> dict:
    """
    First-pilot surface inspired by school feedback:
    licence + vehicle-document tracking with renewal reminders.
    """
    docs = store.all_documents()
    overdue = [d for d in docs if d.status == "OVERDUE"]
    due_soon = [d for d in docs if d.status == "DUE_SOON"]
    due_this_week = [d for d in due_soon if d.days_until_expiry <= 7]

    reminder_candidates = []
    for d in docs:
        targets = reminder_targets_for_days(d.days_until_expiry, REMINDER_OFFSET_DAYS)
        if targets:
            reminder_candidates.append(
                {
                    "entity_type": d.entity_type,
                    "entity_id": d.entity_id,
                    "doc_type": d.doc_type,
                    "expiry_date": d.expiry_date,
                    "days_until_expiry": d.days_until_expiry,
                    "status": d.status,
                    "offsets": targets,
                    "catch_up": any(o != d.days_until_expiry and o != -1 for o in targets)
                    or (d.days_until_expiry >= 0 and d.days_until_expiry not in REMINDER_OFFSET_DAYS and targets),
                }
            )

    queued = list_reminders(store.session, store.school_id, status="queued")
    calendar = upcoming_calendar(store, horizon_days=60)
    gate = gate_status(store.session)

    return {
        "school_id": store.school_id,
        "today": store.today.isoformat(),
        "pilot_focus": ["licence_tracking", "vehicle_documents", "renewal_reminders"],
        "summary": {
            "overdue": len(overdue),
            "due_soon": len(due_soon),
            "due_this_week": len(due_this_week),
            "reminder_candidates": len(reminder_candidates),
            "reminders_queued": len(queued),
            "due_soon_window_days": DUE_SOON_DAYS,
            "reminder_offsets": list(REMINDER_OFFSET_DAYS),
            "policy": gate["policy"],
            "gate_open": gate["gate_open"],
            "policy_reason": gate["reason"],
        },
        "overdue": [
            {
                "entity_type": d.entity_type,
                "entity_id": d.entity_id,
                "doc_type": d.doc_type,
                "expiry_date": d.expiry_date,
                "days_until_expiry": d.days_until_expiry,
            }
            for d in sorted(overdue, key=lambda x: x.days_until_expiry)
        ],
        "due_this_week": [
            {
                "entity_type": d.entity_type,
                "entity_id": d.entity_id,
                "doc_type": d.doc_type,
                "expiry_date": d.expiry_date,
                "days_until_expiry": d.days_until_expiry,
            }
            for d in sorted(due_this_week, key=lambda x: x.days_until_expiry)
        ],
        "reminder_candidates": reminder_candidates[:40],
        "calendar_preview": calendar["items"][:15],
        "migration_tip": (
            "Most schools still track renewals on paper or spreadsheets. "
            "Use Import Excel / CSV templates to migrate licences and vehicle documents in one pass, "
            "then send the morning email, WhatsApp, and SMS so nothing slips past the 30/14/7 windows."
        ),
        "next_actions": _next_actions(overdue, due_this_week, reminder_candidates, queued),
        "disclaimer": DISCLAIMER,
    }


def _next_actions(overdue, due_this_week, reminder_candidates, queued) -> list[str]:
    actions: list[str] = [
        "Outreach uses the 30/14/7 calendar. The late-renewal model is not in production."
    ]
    if overdue:
        actions.append(f"Clear {len(overdue)} overdue licence/vehicle document(s) first — these are the highest-risk failures.")
    if due_this_week:
        actions.append(f"Book renewals for {len(due_this_week)} document(s) due within 7 days.")
    catchups = [c for c in reminder_candidates if c.get("catch_up")]
    if catchups:
        actions.append(
            f"Send email, WhatsApp, and SMS for {len(catchups)} document(s) that missed a 30/14/7 day."
        )
    elif reminder_candidates and not queued:
        actions.append(
            f"Send today's email, WhatsApp, and SMS for {len(reminder_candidates)} document(s)."
        )
    if queued:
        actions.append(f"Open the prepared email, WhatsApp, and SMS for {len(queued)} update(s).")
    if not actions:
        actions.append("Pilot looks clear — keep the daily reminder plan running.")
    return actions


def week_buckets(store: ComplianceStore) -> dict:
    """Group upcoming expiries by week for the pilot calendar UI."""
    today = store.today
    calendar = upcoming_calendar(store, horizon_days=56)
    buckets: dict[str, list] = {}
    for item in calendar["items"]:
        days = item["days_until_expiry"]
        if days < 0:
            key = "overdue"
        else:
            week_start = today + timedelta(days=(days // 7) * 7)
            key = week_start.isoformat()
        buckets.setdefault(key, []).append(item)
    return {
        "school_id": store.school_id,
        "today": today.isoformat(),
        "buckets": [{"week": k, "items": v, "count": len(v)} for k, v in buckets.items()],
    }
