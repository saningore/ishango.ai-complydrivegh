"""End-to-end pipeline: bootstrap OPS → knowledge ingest → calendar policy scores."""

from __future__ import annotations

from sqlalchemy import func, select

from complydrive.config import DEFAULT_SCHOOL_ID
from complydrive.db.bootstrap import bootstrap_database
from complydrive.db.models import KnowledgeDocument
from complydrive.db.session import get_session_factory
from complydrive.knowledge.ingest import run_knowledge_pipeline
from complydrive.ml.policy import apply_production_policy
from complydrive.pipeline.checks import fleet_quality_checks
from complydrive.services.reminders import plan_baseline_reminders
from complydrive.store.compliance_store import ComplianceStore


def validate_raw_tables(store: ComplianceStore) -> dict[str, int]:
    renewals = store.renewal_history_frame()
    required = {
        "drivers": store.dashboard().total_drivers,
        "vehicles": store.dashboard().total_vehicles,
        "renewals": len(renewals),
    }
    if any(count == 0 for count in required.values()):
        raise ValueError(f"Empty tables: {required}")
    return required


def run_pipeline(
    *,
    school_id: str = DEFAULT_SCHOOL_ID,
    database_url: str | None = None,
    auto_approve_knowledge: bool = True,
) -> dict:
    factory = get_session_factory(database_url)
    session = factory()
    try:
        bootstrap = bootstrap_database(session, school_id=school_id)
        knowledge = run_knowledge_pipeline(session, auto_approve=auto_approve_knowledge)

        knowledge["approved"] = int(
            session.scalar(
                select(func.count())
                .select_from(KnowledgeDocument)
                .where(KnowledgeDocument.status == "approved")
            )
            or 0
        )
        knowledge["pending_review"] = int(
            session.scalar(
                select(func.count())
                .select_from(KnowledgeDocument)
                .where(KnowledgeDocument.status == "pending_review")
            )
            or 0
        )
        reminders = plan_baseline_reminders(session, school_id)
        session.commit()
        reminders_queued = len(reminders)
    finally:
        session.close()

    store = ComplianceStore(school_id=school_id, database_url=database_url, bootstrap=True)
    try:
        counts = validate_raw_tables(store)
        quality = fleet_quality_checks(store.session, store.school_id)
        policy = apply_production_policy(store)
        return {
            "tables": counts,
            "quality": quality,
            "bootstrap": bootstrap,
            "knowledge": knowledge,
            "reminders_queued": reminders_queued,
            "model": policy,
            "evaluation": {
                "gate_open": policy["gate_open"],
                "production_policy": policy["policy"],
                "reason": policy["reason"],
            },
            "risk_scores_updated": policy["risk_scores_updated"],
        }
    finally:
        store.close()
