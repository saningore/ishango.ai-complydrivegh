from complydrive.db.models import DecisionSnapshot
from complydrive.ml.policy import apply_production_policy, gate_status
from complydrive.services.reminders import plan_baseline_reminders
from complydrive.services.renewals import default_new_expiry, record_renewal
from complydrive.store.compliance_store import ComplianceStore


def test_production_gate_stays_closed_on_sample_history(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        gate = gate_status(store.session)
        assert gate["gate_open"] is False
        assert gate["policy"] == "baseline_reminder_rule"
        report = apply_production_policy(store)
        store.session.commit()
        assert report["risk_scores_updated"] >= 1
        assert report["production_eligible"] is False
    finally:
        store.close()


def test_snapshots_label_only_after_renewal(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        plan_baseline_reminders(store.session, store.school_id, today=reference_date)
        store.session.commit()
        open_rows = store.session.query(DecisionSnapshot).all()
        assert open_rows
        assert all(row.outcome_was_late is None for row in open_rows)
        record_renewal(
            store.session,
            school_id=store.school_id,
            entity_type="driver",
            entity_id="drv001",
            doc_type="LICENCE",
            new_expiry=default_new_expiry(reference_date),
            renewed_on=reference_date,
            actor="test",
        )
        store.session.commit()
        labelled = (
            store.session.query(DecisionSnapshot)
            .filter(DecisionSnapshot.entity_id == "drv001", DecisionSnapshot.outcome_was_late.is_not(None))
            .all()
        )
        assert labelled
    finally:
        store.close()
