"""Time-ordered training comparison for late renewal.

The sample renewal file defines was_late from days_before_expiry, so a model
fit on it is logged and then kept out of outreach. A later window of decision
snapshots is the only dataset that can open the production gate.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier

TREE_RECALL_MARGIN = 0.05
CONTACT_BUDGET = 0.3
FEATURE_COLS = ["doc_type", "days_before_expiry", "prior_late_count", "reminders_sent"]
DECISION_FEATURES = ["doc_type", "prior_late_count", "reminders_sent"]
TARGET = "was_late"
ALLOWED_FEATURES = tuple(FEATURE_COLS)
FORBIDDEN_FEATURES = ("full_name", "phone", "gender", "age", "driver_id")
CANDIDATE_KINDS = ("logistic_regression", "tree", "random_forest", "hist_gradient_boosting")
RANKING_KEYS = ("pr_auc", "roc_auc", "recall_at_budget", "ece", "n_test")


def _budget_cutoff(count: int, fraction: float = CONTACT_BUDGET) -> int:
    return max(1, int(count * fraction))


def _predict_at_budget(scores: list[float], fraction: float = CONTACT_BUDGET) -> list[int]:
    chosen = set(_top_indexes(scores, _budget_cutoff(len(scores), fraction)))
    return [1 if index in chosen else 0 for index in range(len(scores))]


def _top_indexes(scores: list[float], limit: int) -> list[int]:
    return sorted(range(len(scores)), key=lambda index: scores[index], reverse=True)[:limit]


def _recall_at_budget(labels: list[int], scores: list[float]) -> float:
    positives = [index for index, value in enumerate(labels) if value == 1]
    if not positives:
        return 0.0
    chosen = _top_indexes(scores, _budget_cutoff(len(labels)))
    return len(set(chosen) & set(positives)) / len(positives)


def _plain(value):
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, (np.floating, float)):
        return float(value)
    if isinstance(value, (np.integer, int)) and not isinstance(value, bool):
        return int(value)
    return value


def time_split(frame: pd.DataFrame, date_col: str = "renewed_on", test_fraction: float = 0.25):
    """Earlier rows train. The latest slice is the only test."""
    ordered = frame.sort_values(date_col).reset_index(drop=True)
    cut = int(len(ordered) * (1 - test_fraction))
    cut = min(max(cut, 1), len(ordered) - 1)
    return ordered.iloc[:cut].copy(), ordered.iloc[cut:].copy()


def expected_calibration_error(labels, probabilities, bins: int = 10) -> float:
    y = np.asarray(labels, dtype=float)
    prob = np.asarray(probabilities, dtype=float)
    if len(y) == 0:
        return 0.0
    edges = np.linspace(0.0, 1.0, bins + 1)
    total = 0.0
    for index in range(bins):
        low, high = edges[index], edges[index + 1]
        if index == bins - 1:
            mask = (prob >= low) & (prob <= high)
        else:
            mask = (prob >= low) & (prob < high)
        count = int(mask.sum())
        if count == 0:
            continue
        total += (count / len(y)) * abs(float(y[mask].mean()) - float(prob[mask].mean()))
    return float(total)


def _numeric_columns(features: list[str]) -> list[str]:
    return [column for column in features if column != "doc_type"]


def _preprocessor(features: list[str] | None = None) -> ColumnTransformer:
    columns = list(features or FEATURE_COLS)
    transformers = []
    if "doc_type" in columns:
        transformers.append(("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), ["doc_type"]))
    numeric = _numeric_columns(columns)
    if numeric:
        transformers.append(("num", StandardScaler(), numeric))
    return ColumnTransformer(transformers=transformers, sparse_threshold=0)


def _estimator(kind: str):
    if kind == "tree":
        return DecisionTreeClassifier(max_depth=3, min_samples_leaf=5, class_weight="balanced", random_state=42)
    if kind == "random_forest":
        return RandomForestClassifier(
            n_estimators=120,
            max_depth=4,
            min_samples_leaf=5,
            class_weight="balanced",
            random_state=42,
            n_jobs=1,
        )
    if kind == "hist_gradient_boosting":
        return HistGradientBoostingClassifier(
            max_depth=3,
            max_iter=120,
            learning_rate=0.08,
            min_samples_leaf=8,
            class_weight="balanced",
            early_stopping=False,
            random_state=42,
        )
    return LogisticRegression(max_iter=500, class_weight="balanced")


def _fit(kind: str, features: list[str] | None = None) -> Pipeline:
    columns = list(features or FEATURE_COLS)
    mapped = "tree" if kind == "tree" else kind
    return Pipeline(steps=[("prep", _preprocessor(columns)), ("clf", _estimator(mapped))])


def calibration_table(labels, probabilities, bins: int = 10) -> list[dict]:
    y = np.asarray(labels, dtype=float)
    prob = np.clip(np.asarray(probabilities, dtype=float), 0.0, 1.0)
    edges = np.linspace(0.0, 1.0, bins + 1)
    rows = []
    for index in range(bins):
        low, high = float(edges[index]), float(edges[index + 1])
        if index == bins - 1:
            mask = (prob >= low) & (prob <= high)
        else:
            mask = (prob >= low) & (prob < high)
        count = int(mask.sum())
        rows.append(
            {
                "low": round(low, 2),
                "high": round(high, 2),
                "count": count,
                "mean_predicted": None if count == 0 else round(float(prob[mask].mean()), 4),
                "fraction_positive": None if count == 0 else round(float(y[mask].mean()), 4),
            }
        )
    return rows


def metrics_from_scores(labels, probabilities) -> dict:
    """Ranking metrics plus the accuracy family, so a leaderboard cannot hide a missed renewal."""
    y = [int(value) for value in labels]
    prob = [float(min(1.0, max(0.0, value))) for value in probabilities]
    n_test = len(y)
    blank = {
        "accuracy": None,
        "precision": None,
        "recall": None,
        "f1_score": None,
        "pr_auc": None,
        "roc_auc": None,
        "recall_at_budget": None,
        "precision_at_budget": None,
        "ece": None,
        "brier": None,
        "n_test": n_test,
        "positive_rate": (sum(y) / n_test) if n_test else None,
        "confusion_at_half": None,
        "confusion_at_budget": None,
        "report_at_half": None,
        "calibration": None,
    }
    if n_test == 0 or len(set(y)) < 2:
        return blank
    at_half = [1 if score >= 0.5 else 0 for score in prob]
    at_budget = _predict_at_budget(prob)
    return {
        "accuracy": float(accuracy_score(y, at_half)),
        "precision": float(precision_score(y, at_half, zero_division=0)),
        "recall": float(recall_score(y, at_half, zero_division=0)),
        "f1_score": float(f1_score(y, at_half, zero_division=0)),
        "pr_auc": float(average_precision_score(y, prob)),
        "roc_auc": float(roc_auc_score(y, prob)),
        "recall_at_budget": float(_recall_at_budget(y, prob)),
        "precision_at_budget": float(precision_score(y, at_budget, zero_division=0)),
        "ece": expected_calibration_error(y, prob),
        "brier": float(brier_score_loss(y, prob)),
        "n_test": n_test,
        "positive_rate": sum(y) / n_test,
        "confusion_at_half": confusion_matrix(y, at_half, labels=[0, 1]).tolist(),
        "confusion_at_budget": confusion_matrix(y, at_budget, labels=[0, 1]).tolist(),
        "report_at_half": _plain(
            classification_report(y, at_half, target_names=["on_time", "late"], zero_division=0, output_dict=True)
        ),
        "calibration": calibration_table(y, prob),
    }


def _metrics(pipeline: Pipeline, test: pd.DataFrame, features: list[str] | None = None) -> dict:
    columns = list(features or FEATURE_COLS)
    y = test[TARGET].astype(int).tolist()
    if len(set(y)) < 2:
        return {"pr_auc": None, "roc_auc": None, "recall_at_budget": None, "ece": None, "n_test": len(test)}
    prob = pipeline.predict_proba(test[columns])[:, 1]
    full = metrics_from_scores(y, prob)
    return {key: full[key] for key in RANKING_KEYS}


def score_pipeline(pipeline: Pipeline, test: pd.DataFrame, features: list[str]) -> dict:
    y = test[TARGET].astype(int).tolist()
    prob = pipeline.predict_proba(test[list(features)])[:, 1]
    return metrics_from_scores(y, prob)


def fit_candidates(
    train: pd.DataFrame,
    test: pd.DataFrame,
    kinds: tuple[str, ...] = CANDIDATE_KINDS,
    features: list[str] | None = None,
) -> tuple[dict[str, Pipeline], dict[str, dict]]:
    columns = list(features or FEATURE_COLS)
    fitted: dict[str, Pipeline] = {}
    scores: dict[str, dict] = {}
    for kind in kinds:
        pipeline = _fit(kind, columns)
        pipeline.fit(train[columns], train[TARGET].astype(int))
        fitted[kind] = pipeline
        scores[kind] = _metrics(pipeline, test, columns)
    return fitted, scores


def choose_estimator(scores: dict[str, dict]) -> str:
    """Keep logistic regression unless a challenger wins recall by a clear margin and holds PR-AUC.

    The margin is always measured against logistic regression. A more complex model
    replaces a simpler challenger only when its recall at the contact budget is strictly higher.
    """
    if "logistic_regression" not in scores:
        return max(
            scores,
            key=lambda name: (scores[name].get("recall_at_budget") or -1, scores[name].get("pr_auc") or -1),
        )
    logistic = scores["logistic_regression"]
    logistic_recall = logistic.get("recall_at_budget")
    logistic_pr = logistic.get("pr_auc")
    if logistic_recall is None or logistic_pr is None:
        return "logistic_regression"
    chosen = "logistic_regression"
    for name, row in scores.items():
        if name == "logistic_regression":
            continue
        recall = row.get("recall_at_budget")
        pr_auc = row.get("pr_auc")
        if recall is None or pr_auc is None:
            continue
        if recall < logistic_recall + TREE_RECALL_MARGIN or pr_auc < logistic_pr:
            continue
        current = scores[chosen].get("recall_at_budget")
        if chosen == "logistic_regression" or (current is not None and recall > current):
            chosen = name
    return chosen


def compare_estimators(train: pd.DataFrame, test: pd.DataFrame) -> tuple[Pipeline, str, dict]:
    """Keep logistic regression unless a depth-3 tree wins recall by a clear margin."""
    fitted, scores = fit_candidates(train, test, kinds=("logistic_regression", "tree"), features=FEATURE_COLS)
    chosen = choose_estimator(scores)
    return fitted[chosen], chosen, scores


def _model_columns(pipeline: Pipeline) -> list[str]:
    columns: list[str] = []
    for _name, transformer, cols in pipeline.named_steps["prep"].transformers:
        if transformer == "drop" or cols == "drop":
            continue
        columns.extend(list(cols))
    return columns


def explain_model(pipeline: Pipeline, row: pd.DataFrame) -> str:
    """One sentence from coefficients or impurity importances."""
    clf = pipeline.named_steps["clf"]
    if not hasattr(clf, "coef_"):
        if hasattr(clf, "feature_importances_"):
            names = list(pipeline.named_steps["prep"].get_feature_names_out())
            ranked = sorted(
                (
                    (names[index].split("__")[-1], float(clf.feature_importances_[index]))
                    for index in range(len(names))
                ),
                key=lambda item: item[1],
                reverse=True,
            )
            top = [f"{name} ({value:.2f})" for name, value in ranked[:3] if value >= 0.01]
            if not top:
                return "No single feature dominates this score."
            return "Largest importances: " + ", ".join(top) + "."
        return "This score has no single coefficient."
    columns = _model_columns(pipeline)
    prepared = pipeline.named_steps["prep"].transform(row[columns])
    values = prepared.toarray()[0] if hasattr(prepared, "toarray") else np.asarray(prepared)[0]
    names = list(pipeline.named_steps["prep"].get_feature_names_out())
    ranked = sorted(
        ((names[i].split("__")[-1], float(values[i] * clf.coef_[0][i])) for i in range(len(names))),
        key=lambda item: abs(item[1]),
        reverse=True,
    )
    top = [f"{name} ({value:+.2f})" for name, value in ranked[:3] if abs(value) >= 0.01]
    if not top:
        return "No single feature dominates this score."
    return "Largest factors: " + ", ".join(top) + "."


def log_experiment(model_dir: Path, payload: dict, model_path: Path | None = None) -> Path:
    """Write one run beside the model. Use MLflow when it is installed."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    folder = model_dir / "experiments"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{stamp}.json"
    payload["mlflow"] = "json_only"
    try:
        import mlflow

        mlflow.set_tracking_uri((model_dir / "mlruns").as_uri())
        with mlflow.start_run(run_name=stamp):
            mlflow.log_params(
                {key: str(payload[key]) for key in ("chosen_estimator", "split", "model_version") if key in payload}
            )
            flat = {
                "roc_auc": payload.get("roc_auc"),
                "pr_auc": payload.get("pr_auc"),
                "ece": payload.get("ece"),
                "recall_at_budget": payload.get("recall_at_budget"),
            }
            mlflow.log_metrics({key: float(value) for key, value in flat.items() if isinstance(value, (int, float))})
            if model_path and model_path.exists():
                mlflow.log_artifact(str(model_path))
        payload["mlflow"] = "logged"
    except ImportError:
        payload["mlflow"] = "json_only"
    except Exception:
        payload["mlflow"] = "json_only"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path
