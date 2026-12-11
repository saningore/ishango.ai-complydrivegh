"""Monday 06:30 Accra job. Deploy this function to Prefect Cloud."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from prefect import flow, task  # noqa: E402

from complydrive.config import reference_today  # noqa: E402
from complydrive.services.morning_ops import (  # noqa: E402
    active_school_ids,
    record_school_failure,
    run_school_monday_note,
)


@task(name="school-monday-note", retries=2, retry_delay_seconds=30)
def monday_note_task(school_id: str, today_iso: str) -> dict:
    return run_school_monday_note(school_id, date.fromisoformat(today_iso))


@flow(name="monday_yard_note", log_prints=True)
def monday_yard_note() -> dict:
    today = reference_today()
    if today.weekday() != 0:
        print(f"Skipped: {today.isoformat()} is not a Monday")
        return {"skipped": True, "schools": 0, "failed": 0, "results": []}
    results: list[dict] = []
    for school_id in active_school_ids():
        try:
            results.append(monday_note_task(school_id, today.isoformat()))
        except Exception as exc:
            print(f"{school_id} note failed: {exc}")
            try:
                results.append(record_school_failure(school_id, today, exc, flow_name="monday_note"))
            except Exception:
                results.append({"school_id": school_id, "status": "failed", "detail": str(exc)[:500]})
    failed = sum(1 for row in results if row.get("status") == "failed")
    print(f"Monday notes: {len(results)} school(s), {failed} failed")
    return {"skipped": False, "schools": len(results), "failed": failed, "results": results}
