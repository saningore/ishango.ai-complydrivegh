from datetime import date

from complydrive.services.reminders import (
    baseline_should_remind,
    plan_baseline_reminders,
    reminder_targets_for_days,
)
from complydrive.store.compliance_store import ComplianceStore


def test_reminder_targets_exact_and_overdue():
    assert reminder_targets_for_days(30) == [30]
    assert reminder_targets_for_days(14) == [14]
    assert reminder_targets_for_days(7) == [7]
    assert reminder_targets_for_days(-3) == [-1]
    assert reminder_targets_for_days(90) == []


def test_reminder_targets_catchup_missed_window():
    # Missed the exact day-30 hit; still inside the window
    assert reminder_targets_for_days(25) == [30]
    # Inside 14-day window after missing day 14
    assert reminder_targets_for_days(10) == [14]
    # Inside 7-day window
    assert reminder_targets_for_days(3) == [7]


def test_baseline_should_remind_includes_catchup():
    today = date(2026, 11, 10)
    assert baseline_should_remind("2026-12-05", today) is True  # 25 days → catch-up 30
    assert baseline_should_remind("2027-06-01", today) is False


def test_plan_catchup_does_not_spam_same_offset(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        first = plan_baseline_reminders(store.session, store.school_id, today=reference_date)
        store.session.commit()
        second = plan_baseline_reminders(store.session, store.school_id, today=reference_date)
        store.session.commit()
        # Same-day / lookback dedupe should prevent a second full wave
        assert len(second) == 0
        assert len(first) >= 1
    finally:
        store.close()
