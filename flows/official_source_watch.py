"""Monday 07:00 Accra job. Deploy this function to Prefect Cloud."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from prefect import flow, task  # noqa: E402

from complydrive.services.source_watch import official_sources, watch_official_sources  # noqa: E402


@task(name="official-pages", retries=1, retry_delay_seconds=60)
def official_pages_task() -> dict:
    return watch_official_sources(sources=official_sources())


@flow(name="official_source_watch", log_prints=True)
def official_source_watch() -> dict:
    result = official_pages_task()
    print(result.get("detail", ""))
    return result
