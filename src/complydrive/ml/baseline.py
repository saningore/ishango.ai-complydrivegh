from __future__ import annotations

import pandas as pd

from complydrive.config import BASELINE_NAME, REMINDER_OFFSET_DAYS


def baseline_late_probability(row: pd.Series, offsets: tuple[int, ...] = REMINDER_OFFSET_DAYS) -> float:
    """
    Simple heuristic baseline: higher risk when renewing very close to / after expiry
    and when few reminders were sent relative to urgency.
    """
    days = int(row["days_before_expiry"])
    reminders = int(row.get("reminders_sent", 0))
    if days < 0:
        return min(0.95, 0.7 + 0.05 * min(5, abs(days)) - 0.03 * reminders)
    if days in offsets or days <= min(offsets):
        return min(0.85, 0.45 + (min(offsets) - min(days, min(offsets))) * 0.02 - 0.04 * reminders)
    if days <= max(offsets):
        return 0.35
    return 0.15


def score_baseline(frame: pd.DataFrame) -> pd.Series:
    return frame.apply(baseline_late_probability, axis=1)


def baseline_meta() -> dict:
    return {"name": BASELINE_NAME, "offsets": list(REMINDER_OFFSET_DAYS)}
