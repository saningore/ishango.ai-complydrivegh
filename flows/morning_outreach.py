"""Daily 06:00 Accra job. Deploy this function to Prefect Cloud."""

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
    run_school_morning,
)


@task(name="school-morning", retries=2, retry_delay_seconds=30)
def school_morning_task(school_id: str, today_iso: str) -> dict:
    return run_school_morning(school_id, date.fromisoformat(today_iso))


@flow(name="morning_outreach", log_prints=True)
def morning_outreach() -> dict:
    today = reference_today()
    results: list[dict] = []
    for school_id in active_school_ids():
        try:
            results.append(school_morning_task(school_id, today.isoformat()))
        except Exception as exc:
            print(f"{school_id} failed: {exc}")
            try:
                results.append(record_school_failure(school_id, today, exc))
            except Exception:
                results.append({"school_id": school_id, "status": "failed", "detail": str(exc)[:500]})
    failed = sum(1 for row in results if row.get("status") == "failed")
    print(f"Morning outreach: {len(results)} school(s), {failed} failed")
    return {"schools": len(results), "failed": failed, "results": results}
