from complydrive.services.billing import PLAN_PRICES_GHS, create_checkout_stub, get_subscription
from complydrive.services.reminders import dispatch_queued_reminders, list_reminders, plan_baseline_reminders
from complydrive.store.compliance_store import ComplianceStore


def test_plan_and_dispatch_reminders(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        created = plan_baseline_reminders(store.session, store.school_id, today=reference_date)
        store.session.commit()
        # On 2026-11-10, drv005 licence expires 2026-11-28 -> 18 days (not exact offset)
        # overdue docs should create offset=-1 reminders
        assert isinstance(created, list)
        queued = list_reminders(store.session, store.school_id, status="queued")
        assert len(queued) >= 1
        sent = dispatch_queued_reminders(store.session, store.school_id)
        store.session.commit()
        assert sent == len(queued)
    finally:
        store.close()


def test_billing_checkout_stub(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        payload = create_checkout_stub(store.session, store.school_id, plan="growth")
        store.session.commit()
        assert payload["amount_ghs"] == PLAN_PRICES_GHS["growth"]
        assert "checkout_url" in payload
        sub = get_subscription(store.session, store.school_id)
        assert sub is not None
        assert sub.plan == "growth"
    finally:
        store.close()
