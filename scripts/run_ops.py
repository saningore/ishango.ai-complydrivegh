#!/usr/bin/env python3
"""Run one ops job locally, without a Prefect worker.

Usage: python scripts/run_ops.py morning|monday|sources
"""

from __future__ import annotations

import sys

from complydrive.services.morning_ops import run_monday_notes, run_morning_all
from complydrive.services.source_watch import watch_official_sources


def main() -> None:
    kind = sys.argv[1] if len(sys.argv) > 1 else "morning"
    if kind == "morning":
        result = run_morning_all()
    elif kind == "monday":
        result = run_monday_notes()
    elif kind == "sources":
        result = watch_official_sources()
    else:
        raise SystemExit("Use morning, monday, or sources")
    print(result)


if __name__ == "__main__":
    main()
