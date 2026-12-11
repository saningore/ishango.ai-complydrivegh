"""Dagster-style asset functions (runnable without Dagster UI via pipeline.etl)."""

from __future__ import annotations

from complydrive.pipeline.etl import run_pipeline


def complydrive_full_pipeline_asset() -> dict:
    """Single asset entrypoint mirroring Ishango Dagster labs."""
    return run_pipeline(auto_approve_knowledge=True)
