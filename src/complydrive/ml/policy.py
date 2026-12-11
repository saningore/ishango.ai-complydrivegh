"""Production outreach policy.

The calendar rule runs until decision-time snapshots, labeled by a later
renewal, beat that rule on a later time window. Renewal-history rows are not
that dataset: on the sample file, was_late is exactly days_before_expiry < 0.
"""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.config import BASELINE_NAME, MODEL_DIR
from complydrive.db.models import DecisionSnapshot
from complydrive.ml.baseline import baseline_late_probability

MIN_LABELED = 200
POLICY_PATH = Path(MODEL_DIR) / "policy_status.json"
SNAPSHOT_MODEL_PATH = Path(MODEL_DIR) / "outreach_policy.joblib"


def _closed(labeled: int, reason: str) -> dict:
    return {
        "policy": BASELINE_NAME,
        "gate_open": False,
        "labeled_decisions": labeled,
        "minimum_labeled_decisions": MIN_LABELED,
        "reason": reason,
        "production_eligible": False,
    }


def _recall_at_k(labels: list[int], scores: list[float]) -> float:
    positives = [i for i, value in enumerate(labels) if value == 1]
    if not positives:
        return 0.0
    k = max(1, int(len(labels) * 0.3))
    order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:k]
    return len(set(order) & set(positives)) / len(positives)


def gate_status(session: Session | None) -> dict:
    if session is None:
        return _closed(0, "No database session.")
    rows = list(
        session.scalars(
            select(DecisionSnapshot).where(DecisionSnapshot.outcome_was_late.is_not(None))
        ).all()
    )
    labeled = len(rows)
    base_reason = (
        f"{labeled} labeled decision snapshot(s). A model replaces the calendar only after "
        f"at least {MIN_LABELED} snapshots, taken before the outcome, beat the calendar "
        "rule on a later time window. Sample renewal rows cannot open this gate."
    )
    if labeled < MIN_LABELED:
        return _closed(labeled, base_reason)

    frame = pd.DataFrame(
        [
            {
                "decided_on": row.decided_on,
                "doc_type": row.doc_type,
                "days_until_expiry": row.days_until_expiry,
                "prior_late_count": row.prior_late_count,
                "reminders_sent": row.reminders_sent,
                "was_late": int(bool(row.outcome_was_late)),
            }
            for row in rows
        ]
    ).sort_values("decided_on")
    split = max(1, int(len(frame) * 0.75))
    train, test = frame.iloc[:split], frame.iloc[split:]
    if train["was_late"].nunique() < 2 or test["was_late"].nunique() < 2 or len(test) < 20:
        return _closed(labeled, base_reason + " The latest time window does not contain both outcomes.")

    features = ["doc_type", "days_until_expiry", "prior_late_count", "reminders_sent"]
    preprocessor = ColumnTransformer(
        transformers=[
            ("cat", OneHotEncoder(handle_unknown="ignore"), ["doc_type"]),
            ("num", StandardScaler(), ["days_until_expiry", "prior_late_count", "reminders_sent"]),
        ]
    )
    pipeline = Pipeline(
        steps=[
            ("prep", preprocessor),
            ("clf", LogisticRegression(max_iter=500, class_weight="balanced")),
        ]
    )
    pipeline.fit(train[features], train["was_late"].astype(int))
    ml_prob = pipeline.predict_proba(test[features])[:, 1]
    base_prob = [
        score_open_days(int(days), int(reminders))[0]
        for days, reminders in zip(test["days_until_expiry"], test["reminders_sent"], strict=True)
    ]
    y_test = [int(v) for v in test["was_late"]]
    ml_ap = float(average_precision_score(y_test, ml_prob))
    base_ap = float(average_precision_score(y_test, base_prob))
    ml_recall = _recall_at_k(y_test, list(ml_prob))
    base_recall = _recall_at_k(y_test, base_prob)
    if not (ml_ap > base_ap and ml_recall > base_recall):
        return _closed(
            labeled,
            base_reason
            + " The latest window did not beat the calendar on both PR-AUC and recall at the contact budget.",
        )

    SNAPSHOT_MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(pipeline, SNAPSHOT_MODEL_PATH)
    return {
        "policy": "snapshot_late_renewal",
        "gate_open": True,
        "labeled_decisions": labeled,
        "minimum_labeled_decisions": MIN_LABELED,
        "reason": "Decision snapshots beat the calendar rule on a later time window.",
        "production_eligible": True,
        "ml_pr_auc": ml_ap,
        "baseline_pr_auc": base_ap,
    }


def score_open_days(days_until_expiry: int, reminders_sent: int = 0) -> tuple[float, str]:
    prob = float(
        baseline_late_probability(
            pd.Series({"days_before_expiry": int(days_until_expiry), "reminders_sent": int(reminders_sent)})
        )
    )
    if prob >= 0.6:
        band = "high"
    elif prob >= 0.35:
        band = "medium"
    else:
        band = "low"
    return prob, band


def score_driver_production(store, driver_id: str, gate: dict | None = None) -> tuple[float, str, dict]:
    driver = store.get_driver(driver_id)
    gate = gate if gate is not None else gate_status(store.session)
    if driver is None:
        return 0.0, "low", {**gate, "reason": "Driver not found."}
    licence = next((d for d in driver.documents if d.doc_type == "LICENCE"), None)
    days = licence.days_until_expiry if licence else 365
    if gate.get("gate_open") and SNAPSHOT_MODEL_PATH.exists():
        from complydrive.ml.snapshots import _prior_lates, _reminders_sent

        model = joblib.load(SNAPSHOT_MODEL_PATH)
        frame = pd.DataFrame(
            [
                {
                    "doc_type": "LICENCE",
                    "days_until_expiry": days,
                    "prior_late_count": _prior_lates(store.session, store.school_id, driver_id, store.today),
                    "reminders_sent": _reminders_sent(
                        store.session, store.school_id, driver_id, "LICENCE", store.today
                    ),
                }
            ]
        )
        prob = float(model.predict_proba(frame)[0, 1])
        band = "high" if prob >= 0.6 else "medium" if prob >= 0.35 else "low"
        from complydrive.ml.experiment import explain_model

        reason = f"Snapshot model priority {prob:.2f}. {explain_model(model, frame)} {gate['reason']}"
    else:
        prob, band = score_open_days(days)
        reason = f"Calendar priority from {days} day(s) until licence expiry. {gate['reason']}"
    return prob, band, {**gate, "reason": reason}


def apply_production_policy(store) -> dict:
    gate = gate_status(store.session)
    scores: dict[str, tuple[float, str]] = {}
    for driver in store.list_drivers():
        prob, band, _detail = score_driver_production(store, driver.driver_id, gate=gate)
        scores[driver.driver_id] = (prob, band)
    updated = store.persist_risk_scores(scores)
    report = {**gate, "risk_scores_updated": updated}
    POLICY_PATH.parent.mkdir(parents=True, exist_ok=True)
    POLICY_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
