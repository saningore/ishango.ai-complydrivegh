from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from complydrive.config import MODEL_DIR, MODEL_VERSION
from complydrive.ml.baseline import score_baseline
from complydrive.ml.experiment import time_split
from complydrive.ml.risk import TARGET, RiskScorer, enrich_renewals, train_and_save


def evaluate_model_vs_baseline(renewals: pd.DataFrame) -> dict:
    data = enrich_renewals(renewals)
    if data[TARGET].nunique() < 2:
        raise ValueError("Need both classes for evaluation")

    train_df, test_df = time_split(data, "renewed_on")
    y_test = [int(value) for value in test_df[TARGET].astype(int)]
    base_prob = [float(value) for value in score_baseline(test_df).to_numpy()]
    if len(set(y_test)) < 2:
        base_auc = None
        base_ap = None
        base_recall_at_k = None
    else:
        base_auc = float(roc_auc_score(y_test, base_prob))
        base_ap = float(average_precision_score(y_test, base_prob))
        budget = max(1, int(len(y_test) * 0.3))
        positives = {index for index, value in enumerate(y_test) if value == 1}
        base_order = sorted(range(len(base_prob)), key=lambda index: base_prob[index], reverse=True)[:budget]
        base_recall_at_k = len(set(base_order) & positives) / max(1, len(positives))

    # Research artifact only. Production outreach stays on the calendar rule.
    meta = train_and_save(renewals)
    label_is_definition = bool((data[TARGET].astype(int) == (data["days_before_expiry"] < 0).astype(int)).all())
    ml_ap = meta.get("pr_auc")
    ml_recall_at_k = meta.get("recall_at_budget")

    report = {
        "n_train": int(len(train_df)),
        "n_test": int(len(test_df)),
        "ml": {
            "roc_auc": meta.get("roc_auc"),
            "pr_auc": ml_ap,
            "recall_at_k": ml_recall_at_k,
            "model_version": MODEL_VERSION,
            **meta,
        },
        "baseline": {
            "roc_auc": base_auc,
            "pr_auc": base_ap,
            "recall_at_k": base_recall_at_k,
        },
        "beats_baseline_pr_auc": ml_ap is not None and base_ap is not None and ml_ap > base_ap,
        "beats_baseline_recall_at_k": (
            ml_recall_at_k is not None and base_recall_at_k is not None and ml_recall_at_k > base_recall_at_k
        ),
        "label_is_definition": label_is_definition,
        "production_eligible": False,
        "production_block": (
            "was_late is defined by days_before_expiry < 0 and that column is a feature. "
            "This file is a research report. Production uses the calendar rule until "
            "decision snapshots with later outcomes beat it."
            if label_is_definition
            else "Research report. Production eligibility is decided by ml.policy.gate_status."
        ),
    }
    out = Path(MODEL_DIR) / "eval_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def batch_score_drivers(renewals: pd.DataFrame, driver_ids: list[str]) -> dict[str, tuple[float, str]]:
    scorer = RiskScorer()
    if not scorer.load():
        train_and_save(renewals)
        scorer.load()
    return {did: scorer.score_driver(renewals, did) for did in driver_ids}
