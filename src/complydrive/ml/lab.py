"""Late-renewal model lab.

Two experiments are logged on the same time split:

- A leakage audit that keeps days_before_expiry. On the sample file that column
  *is* the label, so a perfect ROC-AUC is recorded and then rejected.
- A decision-time comparison that cannot see that column. Logistic regression
  stays unless a challenger wins recall inside the contact budget by a clear
  margin and does not lose PR-AUC.

Neither result opens outreach. Reminders stay on the calendar until pre-outcome
snapshots beat that calendar on a later window.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import pandas as pd

from complydrive.ml.experiment import (
    CANDIDATE_KINDS,
    CONTACT_BUDGET,
    DECISION_FEATURES,
    FEATURE_COLS,
    FORBIDDEN_FEATURES,
    TARGET,
    choose_estimator,
    explain_model,
    fit_candidates,
    metrics_from_scores,
    score_pipeline,
    time_split,
)
from complydrive.ml.policy import BASELINE_NAME, MIN_LABELED
from complydrive.ml.risk import enrich_renewals

REGISTERED_NAME = "complydrive_late_renewal"
AUDIT_EXPERIMENT = "complydrive-leakage-audit"
DECISION_EXPERIMENT = "complydrive-decision-time"
DISPLAY_KINDS = (*CANDIDATE_KINDS, "prior_late_rule")
LABELS = {
    "logistic_regression": "Logistic regression",
    "tree": "Shallow tree",
    "random_forest": "Random forest",
    "hist_gradient_boosting": "Histogram boosting",
    "prior_late_rule": "Prior-late rule",
}
COLORS = {
    "logistic_regression": "#1d4e89",
    "tree": "#0f766e",
    "random_forest": "#b45309",
    "hist_gradient_boosting": "#6d28d9",
    "prior_late_rule": "#64748b",
}
SLUGS = {
    "logistic_regression": "logistic-regression",
    "tree": "shallow-tree",
    "random_forest": "random-forest",
    "hist_gradient_boosting": "hist-gradient-boosting",
    "prior_late_rule": "prior-late-rule",
}
METRIC_KEYS = (
    "accuracy",
    "precision",
    "recall",
    "f1_score",
    "roc_auc",
    "pr_auc",
    "recall_at_budget",
    "precision_at_budget",
    "ece",
    "brier",
)


def prior_late_probability(prior_late_count: int, reminders_sent: int) -> float:
    """Reference line once the label column is removed. Not the production calendar."""
    raw = 0.22 + 0.12 * int(prior_late_count) - 0.03 * int(reminders_sent)
    return float(min(0.9, max(0.05, raw)))


def _public_metrics(metrics: dict) -> dict:
    published = {}
    for key in METRIC_KEYS:
        value = metrics.get(key)
        published[key] = None if value is None else round(float(value), 6)
    published["n_test"] = int(metrics.get("n_test") or 0)
    rate = metrics.get("positive_rate")
    published["positive_rate"] = None if rate is None else round(float(rate), 6)
    return published


def _bar(value) -> float:
    if value is None:
        return 0.0
    return max(0.0, min(100.0, round(float(value) * 100, 1)))


def _run_row(name: str, metrics: dict, *, selected: bool, rejected: bool) -> dict:
    public = _public_metrics(metrics)
    return {
        "name": name,
        "slug": SLUGS[name],
        "label": LABELS[name],
        "color": COLORS[name],
        "selected": selected,
        "rejected": rejected,
        "bars": {
            "pr_auc": _bar(public["pr_auc"]),
            "recall_at_budget": _bar(public["recall_at_budget"]),
            "roc_auc": _bar(public["roc_auc"]),
        },
        **public,
    }


def _selection_copy(chosen: str, scores: dict[str, dict], rule: dict) -> dict:
    picked = scores[chosen]
    if chosen == "logistic_regression":
        headline = (
            "Logistic regression stays. No challenger gained 5 points of recall "
            "inside the 30% contact budget without giving up PR-AUC."
        )
    else:
        headline = (
            f"{LABELS[chosen]} replaces logistic regression. Recall inside the contact budget "
            "rose by at least 5 points, and PR-AUC did not fall."
        )
    if picked.get("pr_auc") is not None and picked["pr_auc"] >= 0.99:
        window = picked.get("n_test") or "this"
        headline += f" A perfect ranking on {window} later renewals is not a reason to call drivers."
        if picked.get("ece") is not None:
            headline += f" Calibration error is still {picked['ece']:.3f}."
    beats_rule = (
        picked.get("pr_auc") is not None
        and rule.get("pr_auc") is not None
        and picked.get("recall_at_budget") is not None
        and rule.get("recall_at_budget") is not None
        and picked["pr_auc"] > rule["pr_auc"]
        and picked["recall_at_budget"] > rule["recall_at_budget"]
    )
    if beats_rule:
        versus = (
            "On this later window it also ranks above the prior-late rule. "
            "That still does not open the production gate."
        )
    else:
        versus = (
            "On this later window it does not beat the prior-late rule on both PR-AUC "
            "and recall at the budget. Outreach stays on the calendar."
        )
    return {
        "estimator": chosen,
        "label": LABELS[chosen],
        "headline": headline,
        "versus_rule": versus,
        "beats_prior_rule": beats_rule,
    }


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _evaluation_artifacts(metrics: dict) -> dict[str, dict]:
    return {
        "classification_report.json": {
            "threshold": 0.5,
            "labels": ["on_time", "late"],
            "report": metrics.get("report_at_half"),
        },
        "confusion_matrix.json": {
            "labels": ["on_time", "late"],
            "order": "[[tn, fp], [fn, tp]]",
            "at_probability_0_5": metrics.get("confusion_at_half"),
            "at_contact_budget": {
                "fraction": CONTACT_BUDGET,
                "matrix": metrics.get("confusion_at_budget"),
            },
        },
        "calibration.json": {
            "ece": None if metrics.get("ece") is None else round(float(metrics["ece"]), 6),
            "bins": metrics.get("calibration"),
        },
    }


def _dump_artifacts(folder: Path, metrics: dict, pipeline=None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    evaluation = folder / "evaluation"
    for name, payload in _evaluation_artifacts(metrics).items():
        _write_json(evaluation / name, payload)
    if pipeline is not None:
        model_dir = folder / "model"
        model_dir.mkdir(parents=True, exist_ok=True)
        joblib.dump(pipeline, model_dir / "model.joblib")
    return folder


def _model_card(report: dict, factor: str) -> str:
    chosen = report["decision_time"]["selection"]
    return "\n".join(
        [
            "# ComplyDrive late-renewal candidate",
            "",
            "Status: research alias only. Production gate closed.",
            "",
            "## Decision",
            "Who should a driving school remind first when staff time covers about 30% of open renewals?",
            "",
            "## Split",
            (
                f"Time ordered. {report['n_train']} earlier renewals train, "
                f"{report['n_test']} later renewals test. Rows are not shuffled."
            ),
            "",
            "## Features used",
            ", ".join(DECISION_FEATURES),
            "",
            "## Features refused",
            (
                "days_before_expiry on this file, because was_late is exactly days_before_expiry < 0. "
                + ", ".join(FORBIDDEN_FEATURES)
                + "."
            ),
            "",
            "## Selection",
            chosen["headline"],
            chosen["versus_rule"],
            "",
            "## Factor example",
            factor,
            "",
            "## What this model does not do",
            (
                "It does not send reminders. Outreach remains the 30, 14, and 7 day calendar until "
                f"at least {MIN_LABELED} decision snapshots, taken before the outcome, beat that calendar "
                "on a later window."
            ),
            "",
        ]
    )


def _log_mlflow(model_dir: Path, report: dict, bundles: list[dict]) -> dict:
    import os

    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
    os.environ["MLFLOW_UV_AUTO_DETECT"] = "false"
    os.environ["MLFLOW_LOG_UV_FILES"] = "false"
    import mlflow
    from mlflow.tracking import MlflowClient

    database = (model_dir / "mlflow.db").resolve()
    tracking_uri = "sqlite:///" + database.as_posix()
    artifact_root = (model_dir / "mlartifacts").resolve().as_uri()
    mlflow.set_tracking_uri(tracking_uri)
    client = MlflowClient(tracking_uri=tracking_uri)
    for experiment_name in (AUDIT_EXPERIMENT, DECISION_EXPERIMENT):
        if client.get_experiment_by_name(experiment_name) is None:
            client.create_experiment(experiment_name, artifact_location=artifact_root)
    registered_version = None
    for bundle in bundles:
        mlflow.set_experiment(bundle["experiment"])
        with mlflow.start_run(run_name=bundle["slug"]):
            mlflow.log_params(bundle["params"])
            mlflow.log_metrics({key: value for key, value in bundle["metrics"].items() if value is not None})
            mlflow.set_tag("mlflow.note.content", bundle["note"])
            mlflow.set_tag("feature_set", bundle["feature_set"])
            mlflow.set_tag("production_eligible", "false")
            evaluation = bundle["folder"] / "evaluation"
            for path in evaluation.glob("*.json"):
                mlflow.log_artifact(str(path), artifact_path="evaluation")
            model_file = bundle["folder"] / "model" / "model.joblib"
            if model_file.exists():
                mlflow.log_artifact(str(model_file), artifact_path="model")
            card = bundle["folder"] / "model_card.md"
            if card.exists():
                mlflow.log_artifact(str(card))
            if bundle.get("register") and bundle.get("pipeline") is not None:
                info = _log_registered_model(mlflow, bundle["pipeline"])
                run_id = mlflow.active_run().info.run_id
                registered_version = _registered_version(client, info, run_id)
    if registered_version:
        description = (
            "Decision-time late-renewal candidate. The research alias won the time-split lab. "
            "There is no production alias: on the sample file was_late is days_before_expiry < 0, "
            f"and outreach stays on the {BASELINE_NAME} calendar until {MIN_LABELED} pre-outcome "
            "snapshots beat that calendar on a later window."
        )
        client.update_registered_model(REGISTERED_NAME, description=description)
        client.update_model_version(REGISTERED_NAME, registered_version, description=description)
        client.set_registered_model_alias(REGISTERED_NAME, "research", registered_version)
        client.set_model_version_tag(REGISTERED_NAME, registered_version, "production_eligible", "false")
        client.set_model_version_tag(REGISTERED_NAME, registered_version, "gate", "closed")
        client.set_model_version_tag(REGISTERED_NAME, registered_version, "split", "time")
    return {
        "status": "logged",
        "tracking_uri": tracking_uri,
        "registered_model": REGISTERED_NAME if registered_version else None,
        "alias": "research" if registered_version else None,
        "version": registered_version,
        "production_alias": None,
    }


def _log_registered_model(mlflow, pipeline):
    try:
        return mlflow.sklearn.log_model(
            pipeline,
            artifact_path="registered",
            registered_model_name=REGISTERED_NAME,
            pip_requirements=["scikit-learn>=1.5", "pandas>=2.2", "joblib>=1.4"],
        )
    except TypeError:
        return mlflow.sklearn.log_model(pipeline, name="registered", registered_model_name=REGISTERED_NAME)


def _registered_version(client, info, run_id: str) -> str | None:
    version = getattr(info, "registered_model_version", None) if info is not None else None
    if version:
        return str(version)
    found = client.search_model_versions(f"name='{REGISTERED_NAME}'")
    matched = [item for item in found if getattr(item, "run_id", None) == run_id]
    if not matched:
        return None
    return str(matched[-1].version)


def _params(name: str, features: list[str], train_count: int, test_count: int, leaked: bool) -> dict:
    return {
        "estimator": name,
        "random_state": 42,
        "split": "time",
        "test_fraction": 0.25,
        "training_samples": train_count,
        "test_samples": test_count,
        "number_of_features": len(features),
        "features": ",".join(features),
        "class_weight": "none" if name == "prior_late_rule" else "balanced",
        "contact_budget": CONTACT_BUDGET,
        "production_eligible": "false",
        "label_leakage": "true" if leaked else "false",
        "forbidden_features": ",".join(FORBIDDEN_FEATURES),
    }


def run_model_lab(renewals: pd.DataFrame, model_dir: Path | None = None, *, use_mlflow: bool = True) -> dict:
    from complydrive.config import MODEL_DIR

    model_dir = Path(model_dir or MODEL_DIR)
    model_dir.mkdir(parents=True, exist_ok=True)
    data = enrich_renewals(renewals)
    if data[TARGET].nunique() < 2:
        raise ValueError("Need both late and on-time renewals in the model lab.")
    label_is_definition = bool((data[TARGET].astype(int) == (data["days_before_expiry"] < 0).astype(int)).all())
    train, test = time_split(data, "renewed_on")
    audit_fitted, _audit_slim = fit_candidates(train, test, features=list(FEATURE_COLS))
    decision_fitted, decision_slim = fit_candidates(train, test, features=list(DECISION_FEATURES))
    audit_full = {name: score_pipeline(pipe, test, list(FEATURE_COLS)) for name, pipe in audit_fitted.items()}
    decision_full = {
        name: score_pipeline(pipe, test, list(DECISION_FEATURES)) for name, pipe in decision_fitted.items()
    }
    rule_scores = [
        prior_late_probability(int(prior), int(sent))
        for prior, sent in zip(test["prior_late_count"], test["reminders_sent"], strict=True)
    ]
    decision_full["prior_late_rule"] = metrics_from_scores(test[TARGET].astype(int).tolist(), rule_scores)
    chosen = choose_estimator(decision_slim)
    factor = explain_model(decision_fitted[chosen], test[list(DECISION_FEATURES)].head(1))
    selection = _selection_copy(chosen, decision_full, decision_full["prior_late_rule"])

    artifact_root = model_dir / "lab_artifacts"
    bundles = []
    for name in CANDIDATE_KINDS:
        folder = _dump_artifacts(artifact_root / "leakage-audit" / SLUGS[name], audit_full[name], audit_fitted[name])
        bundles.append(
            {
                "experiment": AUDIT_EXPERIMENT,
                "slug": SLUGS[name],
                "feature_set": "label_column",
                "folder": folder,
                "pipeline": audit_fitted[name],
                "register": False,
                "params": _params(name, list(FEATURE_COLS), len(train), len(test), True),
                "metrics": _public_metrics(audit_full[name]),
                "note": (
                    "Rejected. days_before_expiry defines was_late on this file, so this score is not a forecast."
                ),
            }
        )
    for name in DISPLAY_KINDS:
        pipeline = decision_fitted.get(name)
        folder = _dump_artifacts(
            artifact_root / "decision-time" / SLUGS[name],
            decision_full[name],
            pipeline,
        )
        register = name == chosen
        note = "Logged for comparison. Not registered."
        if register:
            note = (
                "Research candidate. Production alias withheld. "
                "Outreach stays on the 30/14/7-day calendar."
            )
            card = _model_card(
                {
                    "n_train": len(train),
                    "n_test": len(test),
                    "decision_time": {"selection": selection},
                },
                factor,
            )
            (folder / "model_card.md").write_text(card, encoding="utf-8")
        bundles.append(
            {
                "experiment": DECISION_EXPERIMENT,
                "slug": SLUGS[name],
                "feature_set": "decision_time",
                "folder": folder,
                "pipeline": pipeline,
                "register": register,
                "params": _params(name, list(DECISION_FEATURES), len(train), len(test), False),
                "metrics": _public_metrics(decision_full[name]),
                "note": note,
            }
        )

    tracking = {"status": "json_only", "tracking_uri": None, "registered_model": None, "alias": None, "version": None}
    if use_mlflow:
        try:
            tracking = _log_mlflow(model_dir, {}, bundles)
        except ImportError:
            tracking["status"] = "json_only"
        except Exception as exc:
            tracking["status"] = "json_only"
            tracking["error"] = str(exc)[:1200]

    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "split": "time",
        "test_fraction": 0.25,
        "contact_budget": CONTACT_BUDGET,
        "n_train": int(len(train)),
        "n_test": int(len(test)),
        "positive_rate_test": decision_full["logistic_regression"].get("positive_rate"),
        "label_is_definition": label_is_definition,
        "production_eligible": False,
        "production_policy": BASELINE_NAME,
        "minimum_labeled_decisions": MIN_LABELED,
        "forbidden_features": list(FORBIDDEN_FEATURES),
        "factor_example": factor,
        "mlflow": tracking,
        "leakage_audit": {
            "experiment": AUDIT_EXPERIMENT,
            "features": list(FEATURE_COLS),
            "rejected": True,
            "reason": (
                "ROC-AUC near 1.00 is the bug. On this file was_late is exactly days_before_expiry < 0, "
                "and that column is a feature. These runs are logged so the mistake is visible, then rejected."
            ),
            "runs": [_run_row(name, audit_full[name], selected=False, rejected=True) for name in CANDIDATE_KINDS],
        },
        "decision_time": {
            "experiment": DECISION_EXPERIMENT,
            "features": list(DECISION_FEATURES),
            "excluded": ["days_before_expiry"],
            "reason": (
                "Scores use only what a school can know without being handed the outcome: "
                "document type, earlier late renewals, and reminders already sent."
            ),
            "selection": selection,
            "runs": [
                _run_row(name, decision_full[name], selected=name == chosen, rejected=False) for name in DISPLAY_KINDS
            ],
        },
    }
    _write_json(model_dir / "lab_report.json", report)
    return report
