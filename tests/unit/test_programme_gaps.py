from datetime import timedelta

from complydrive.agents.loop import allowed_tools, dispatch
from complydrive.db.models import ComplianceCensus, DecisionSnapshot, Reminder
from complydrive.pipeline.checks import fleet_quality_checks
from complydrive.services.outcomes import outcome_report
from complydrive.store.compliance_store import ComplianceStore


def test_fee_tool_stays_closed_until_the_question_is_a_sample(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        assert "get_fees" not in allowed_tools("How do I renew a DVLA licence?")
        assert "get_fees" in allowed_tools("What is the sample licence fee?")
        refused = dispatch("get_fees", store, "How do I renew a DVLA licence?")
        assert refused.refused is True
        unknown = dispatch("drop_database", store, "who is overdue")
        assert unknown.refused is True
    finally:
        store.close()


def test_census_reads_the_count_from_90_days_ago(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        fresh = outcome_report(store)
        assert fresh["overdue_90_days_ago"] is None
        assert "90 days" in fresh["census_note"]
        assert fresh["gate_open"] is False

        store.session.add(
            ComplianceCensus(
                school_id=store.school_id,
                observed_on=reference_date - timedelta(days=90),
                overdue_count=3,
                due_soon_count=1,
                ok_count=4,
            )
        )
        store.session.add(
            DecisionSnapshot(
                school_id=store.school_id,
                entity_type="driver",
                entity_id="drv001",
                doc_type="LICENCE",
                decided_on=reference_date,
                days_until_expiry=14,
                prior_late_count=0,
                reminders_sent=1,
                outcome_was_late=False,
                outcome_on=reference_date,
            )
        )
        store.session.add(
            Reminder(
                school_id=store.school_id,
                entity_type="driver",
                entity_id="drv001",
                doc_type="LICENCE",
                offset_days=14,
                scheduled_for=reference_date,
                status="sent",
                message="Renew the licence.",
            )
        )
        store.session.commit()
        report = outcome_report(store)
        assert report["overdue_90_days_ago"] == 3
        assert report["census_note"] is None
        assert report["contacted_on_time"] == 1
        quality = fleet_quality_checks(store.session, store.school_id)
        assert "checks" in quality
    finally:
        store.close()
