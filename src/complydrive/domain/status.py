from __future__ import annotations

from datetime import date, datetime, timedelta

from complydrive.config import DUE_SOON_DAYS

DocumentStatus = str  # OK | DUE_SOON | OVERDUE


def parse_date(value: str | date | datetime) -> date:
    """Parse ISO dates (YYYY-MM-DD). Rejects empty/invalid values explicitly."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if value is None:
        raise ValueError("date value is required")
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "null"}:
        raise ValueError("date value is required")
    # Guard against Excel serials leaked as bare integers/floats in string form
    if text.replace(".", "", 1).isdigit() and "-" not in text:
        raise ValueError(f"Invalid ISO date (got numeric-looking value): {text!r}")
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError(f"Invalid ISO date: {text!r}") from exc


def days_until_expiry(expiry: str | date, today: date | None = None) -> int:
    """Days until expiry. Negative means already overdue. 0 means expires today."""
    today = today or date.today()
    exp = parse_date(expiry)
    return (exp - today).days


def document_status(expiry: str | date, today: date | None = None, *, due_soon_days: int | None = None) -> DocumentStatus:
    """
    Classify a document by expiry date.

    Rules (pilot-critical — do not change lightly):
    - OVERDUE: expiry day is strictly before today (delta < 0)
    - DUE_SOON: expires today through due_soon_days inclusive (0 <= delta <= window)
    - OK: more than due_soon_days away

    Expires-today is DUE_SOON (still usable that calendar day) so schools act before EOD.
    """
    today = today or date.today()
    window = DUE_SOON_DAYS if due_soon_days is None else due_soon_days
    if window < 0:
        raise ValueError("due_soon_days must be >= 0")
    delta = days_until_expiry(expiry, today)
    if delta < 0:
        return "OVERDUE"
    if delta <= window:
        return "DUE_SOON"
    return "OK"


def urgency_rank(status: DocumentStatus) -> int:
    """Lower = more urgent (for sorting pilot boards)."""
    return {"OVERDUE": 0, "DUE_SOON": 1, "OK": 2}.get(status, 9)


def validate_renewal_dates(
    *,
    old_expiry: date,
    new_expiry: date,
    renewed_on: date,
    today: date | None = None,
) -> list[str]:
    """
    Return soft warnings / hard errors for renewal recording.
    Raises ValueError on hard failures that would corrupt compliance state.
    """
    clock = today or date.today()
    warnings: list[str] = []
    if new_expiry <= renewed_on:
        raise ValueError("new_expiry must be after renewed_on")
    if new_expiry <= old_expiry:
        warnings.append("new_expiry is not after the previous expiry — confirm this is intentional")
    # Guard absurd far-future typos (e.g. year 3026)
    if new_expiry.year - renewed_on.year > 10:
        raise ValueError("new_expiry is more than 10 years after renewed_on — likely a typo")
    if renewed_on > clock + timedelta(days=1):
        # allow +1 for timezone / reference-date skew
        raise ValueError("renewed_on cannot be in the future")
    return warnings
