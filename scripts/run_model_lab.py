#!/usr/bin/env python3
"""Fit the late-renewal lab and log it for the model page and MLflow."""

from __future__ import annotations

import os

import pandas as pd

from complydrive.config import DATA_RAW, MODEL_DIR
from complydrive.ml.lab import run_model_lab


def main() -> None:
    frame = pd.read_csv(DATA_RAW / "renewal_history.csv")
    use_mlflow = os.environ.get("COMPLYDRIVE_MLFLOW", "1").strip().lower() not in {"0", "false", "no"}
    report = run_model_lab(frame, MODEL_DIR, use_mlflow=use_mlflow)
    chosen = report["decision_time"]["selection"]["label"]
    tracking = report["mlflow"]
    print(f"Selected candidate: {chosen}")
    print(report["decision_time"]["selection"]["headline"])
    print(f"Production eligible: {report['production_eligible']}")
    print(f"MLflow: {tracking.get('status')} {tracking.get('tracking_uri') or ''}")
    if tracking.get("error"):
        print(f"MLflow error: {tracking['error']}")
    print("Report: data/models/lab_report.json")
    print("Page: http://127.0.0.1:8080/models")


if __name__ == "__main__":
    main()
