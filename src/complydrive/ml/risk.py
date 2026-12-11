"""Late-renewal risk model (scikit-learn)."""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import pandas as pd

from complydrive.config import MODEL_DIR, MODEL_VERSION
from complydrive.ml.experiment import (
    FEATURE_COLS,
    FORBIDDEN_FEATURES,
    TARGET,
    compare_estimators,
    explain_model,
    log_experiment,
    time_split,
)


def enrich_renewals(renewals: pd.DataFrame) -> pd.DataFrame:
    """Add prior late counts per driver before each renewal event."""
    frame = renewals.sort_values(["driver_id", "renewed_on"]).copy()
    frame["prior_late_count"] = 0
    for _, group in frame.groupby("driver_id"):
        late_cum = group["was_late"].astype(int).cumsum().shift(1).fillna(0).astype(int)
        frame.loc[group.index, "prior_late_count"] = late_cum
    return frame


def train_and_save(renewals: pd.DataFrame, model_dir: Path | None = None) -> dict:
    model_dir = model_dir or MODEL_DIR
    model_dir.mkdir(parents=True, exist_ok=True)
    data = enrich_renewals(renewals)
    if data[TARGET].nunique() < 2:
        raise ValueError("Need both late and on-time renewals in training data.")

    leaked = bool((data[TARGET].astype(int) == (data["days_before_expiry"] < 0).astype(int)).all())
    train, test = time_split(data, "renewed_on")
    pipeline, chosen, comparison = compare_estimators(train, test)
    chosen_metrics = comparison[chosen]
    sample = test[FEATURE_COLS].head(1) if len(test) else train[FEATURE_COLS].head(1)
    reason = (
        "Research model. days_before_expiry defines was_late on the sample file, "
        "so this score is not used for outreach."
        if leaked
        else "Research fit on a time split. Production outreach stays on the calendar until decision snapshots win."
    )
    meta = {
        "model_version": MODEL_VERSION,
        "roc_auc": chosen_metrics["roc_auc"] if chosen_metrics["roc_auc"] is not None else 0.5,
        "pr_auc": chosen_metrics["pr_auc"] if chosen_metrics["pr_auc"] is not None else 0.0,
        "ece": chosen_metrics["ece"],
        "recall_at_budget": chosen_metrics["recall_at_budget"],
        "features": list(FEATURE_COLS),
        "forbidden_features": list(FORBIDDEN_FEATURES),
        "n_train": int(len(train)),
        "n_test": int(len(test)),
        "split": "time",
        "chosen_estimator": chosen,
        "comparison": comparison,
        "factor_example": explain_model(pipeline, sample),
        "production_eligible": False,
        "reason": reason,
    }
    model_path = model_dir / "late_renewal_risk.joblib"
    meta_path = model_dir / "model_meta.json"
    joblib.dump(pipeline, model_path)
    experiment_path = log_experiment(model_dir, meta, model_path)
    meta["experiment"] = experiment_path.name
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


class RiskScorer:
    def __init__(self, model_dir: Path | None = None):
        self.model_dir = model_dir or MODEL_DIR
        self._pipeline = None
        self._meta: dict | None = None

    def load(self) -> bool:
        model_path = self.model_dir / "late_renewal_risk.joblib"
        meta_path = self.model_dir / "model_meta.json"
        if not model_path.exists():
            return False
        self._pipeline = joblib.load(model_path)
        self._meta = json.loads(meta_path.read_text(encoding="utf-8"))
        return True

    @property
    def model_version(self) -> str:
        if self._meta:
            return str(self._meta.get("model_version", MODEL_VERSION))
        return MODEL_VERSION

    def score_driver(self, renewals: pd.DataFrame, driver_id: str) -> tuple[float, str]:
        if self._pipeline is None and not self.load():
            raise FileNotFoundError("Risk model not trained. Run scripts/train_risk_model.py first.")

        data = enrich_renewals(renewals)
        rows = data[data["driver_id"] == driver_id]
        if rows.empty:
            return 0.15, "low"

        latest = rows.sort_values("renewed_on").iloc[-1]
        X = latest[FEATURE_COLS].to_frame().T
        # Ensure numeric columns are numeric after frame transpose
        for col in ["days_before_expiry", "prior_late_count", "reminders_sent"]:
            X[col] = pd.to_numeric(X[col])
        prob = float(self._pipeline.predict_proba(X)[0, 1])
        if prob >= 0.6:
            band = "high"
        elif prob >= 0.35:
            band = "medium"
        else:
            band = "low"
        return prob, band
