from datetime import date

import pytest

from complydrive.domain.status import (
    days_until_expiry,
    document_status,
    parse_date,
    urgency_rank,
    validate_renewal_dates,
)


def test_parse_date_iso():
    assert parse_date("2026-01-15") == date(2026, 1, 15)
    assert parse_date(" 2026-01-15T12:00:00 ") == date(2026, 1, 15)
    assert parse_date(date(2026, 1, 15)) == date(2026, 1, 15)


def test_parse_date_rejects_bad_values():
    with pytest.raises(ValueError):
        parse_date("")
    with pytest.raises(ValueError):
        parse_date("not-a-date")
    with pytest.raises(ValueError):
        parse_date("44927")  # excel serial leaked as string


def test_document_status_overdue(reference_date):
    assert document_status("2026-11-09", reference_date) == "OVERDUE"


def test_document_status_expires_today_is_due_soon(reference_date):
    # Expires today remains actionable the same calendar day (not OVERDUE yet)
    assert document_status("2026-11-10", reference_date) == "DUE_SOON"
    assert days_until_expiry("2026-11-10", reference_date) == 0


def test_document_status_due_soon_boundaries(reference_date):
    assert document_status("2026-11-20", reference_date) == "DUE_SOON"
    # exactly 30 days out (window default)
    assert document_status("2026-12-10", reference_date) == "DUE_SOON"
    # 31 days out → OK
    assert document_status("2026-12-11", reference_date) == "OK"


def test_document_status_ok(reference_date):
    assert document_status("2027-01-01", reference_date) == "OK"


def test_days_until_expiry(reference_date):
    assert days_until_expiry("2026-12-01", reference_date) == 21
    assert days_until_expiry("2026-11-01", reference_date) == -9


def test_custom_due_soon_window(reference_date):
    assert document_status("2026-11-17", reference_date, due_soon_days=7) == "DUE_SOON"
    assert document_status("2026-11-18", reference_date, due_soon_days=7) == "OK"


def test_urgency_rank():
    assert urgency_rank("OVERDUE") < urgency_rank("DUE_SOON") < urgency_rank("OK")


def test_validate_renewal_dates_hard_failures():
    with pytest.raises(ValueError, match="after renewed_on"):
        validate_renewal_dates(
            old_expiry=date(2026, 1, 1),
            new_expiry=date(2025, 12, 1),
            renewed_on=date(2026, 1, 2),
            today=date(2026, 1, 2),
        )
    with pytest.raises(ValueError, match="10 years"):
        validate_renewal_dates(
            old_expiry=date(2026, 1, 1),
            new_expiry=date(2040, 1, 1),
            renewed_on=date(2026, 1, 2),
            today=date(2026, 1, 2),
        )


def test_validate_renewal_dates_soft_warning():
    warnings = validate_renewal_dates(
        old_expiry=date(2027, 1, 1),
        new_expiry=date(2026, 6, 1),
        renewed_on=date(2026, 1, 2),
        today=date(2026, 1, 2),
    )
    # new_expiry after renewed_on but not after old_expiry
    assert warnings
