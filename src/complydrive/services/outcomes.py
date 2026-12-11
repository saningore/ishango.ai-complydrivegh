"""Counts a school can put next to an invoice. No invented fine amounts."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select

from complydrive.db.models import ComplianceCensus, DecisionSnapshot, Reminder
from complydrive.ml.policy import MIN_LABELED, gate_status


def _upsert_census(store) -> ComplianceCensus | None:
    session = store.session
    dash = store.dashboard()
    row = session.scalar(
        select(ComplianceCensus).where(
            ComplianceCensus.school_id == store.school_id,
            ComplianceCensus.observed_on == store.today,
        )
    )
    if row is None:
        row = ComplianceCensus(
            school_id=store.school_id,
            observed_on=store.today,
            overdue_count=dash.overdue_count,
            due_soon_count=dash.due_soon_count,
            ok_count=dash.ok_count,
        )
        session.add(row)
    else:
        row.overdue_count = dash.overdue_count
        row.due_soon_count = dash.due_soon_count
        row.ok_count = dash.ok_count
    session.commit()
    cutoff = store.today - timedelta(days=90)
    return session.scalars(
        select(ComplianceCensus)
        .where(ComplianceCensus.school_id == store.school_id, ComplianceCensus.observed_on <= cutoff)
        .order_by(ComplianceCensus.observed_on.desc())
    ).first()


def _contacted_on_time(store) -> int:
    session = store.session
    on_time = session.scalars(
        select(DecisionSnapshot).where(
            DecisionSnapshot.school_id == store.school_id,
            DecisionSnapshot.outcome_was_late.is_(False),
        )
    ).all()
    keys = {(row.entity_id, row.doc_type) for row in on_time}
    if not keys:
        return 0
    reminders = session.scalars(
        select(Reminder).where(
            Reminder.school_id == store.school_id,
            Reminder.status.in_(("sent", "sent_stub")),
        )
    ).all()
    return sum(1 for row in reminders if (row.entity_id, row.doc_type) in keys)


def outcome_report(store) -> dict:
    session = store.session
    school_id = store.school_id
    gate = gate_status(session)
    labeled = int(
        session.scalar(
            select(func.count())
            .select_from(DecisionSnapshot)
            .where(
                DecisionSnapshot.school_id == school_id,
                DecisionSnapshot.outcome_was_late.is_not(None),
            )
        )
        or 0
    )
    late = int(
        session.scalar(
            select(func.count())
            .select_from(DecisionSnapshot)
            .where(
                DecisionSnapshot.school_id == school_id,
                DecisionSnapshot.outcome_was_late.is_(True),
            )
        )
        or 0
    )
    sent = int(
        session.scalar(
            select(func.count())
            .select_from(Reminder)
            .where(Reminder.school_id == school_id, Reminder.status.in_(("sent", "sent_stub")))
        )
        or 0
    )
    overdue = store.dashboard().overdue_count
    prior = _upsert_census(store)
    contacted = _contacted_on_time(store)
    return {
        "school_id": school_id,
        "policy": gate["policy"],
        "gate_open": gate["gate_open"],
        "labeled_decisions": labeled,
        "labeled_late": late,
        "labeled_on_time": max(0, labeled - late),
        "reminders_marked_sent": sent,
        "overdue_documents": overdue,
        "overdue_90_days_ago": None if prior is None else prior.overdue_count,
        "census_note": None if prior is not None else "No compliance snapshot from 90 days ago yet.",
        "contacted_on_time": contacted,
        "minimum_labeled_decisions_before_model": MIN_LABELED,
        "sms": (
            "Morning updates go by email, WhatsApp, and SMS. "
            "SMS uses the phone link unless COMPLYDRIVE_SMS_WEBHOOK is set."
        ),
        "billing": "No payment is created unless PAYSTACK_SECRET_KEY is set. This report does not estimate fines.",
    }
