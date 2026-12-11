import pandas as pd

from complydrive.ml.baseline import baseline_late_probability, score_baseline
from complydrive.ml.evaluate import evaluate_model_vs_baseline
from complydrive.ml.risk import enrich_renewals, train_and_save
from complydrive.services.reminders import baseline_should_remind


def test_enrich_renewals_prior_late_count():
    df = pd.DataFrame(
        [
            {
                "driver_id": "drv001",
                "renewed_on": "2025-01-01",
                "was_late": 1,
                "doc_type": "LICENCE",
                "days_before_expiry": -5,
                "reminders_sent": 1,
            },
            {
                "driver_id": "drv001",
                "renewed_on": "2026-01-01",
                "was_late": 1,
                "doc_type": "LICENCE",
                "days_before_expiry": -2,
                "reminders_sent": 2,
            },
        ]
    )
    out = enrich_renewals(df)
    latest = out.sort_values("renewed_on").iloc[-1]
    assert int(latest["prior_late_count"]) == 1


def test_train_and_save_produces_model(tmp_path):
    renewals = pd.read_csv("data/raw/renewal_history.csv")
    meta = train_and_save(renewals, tmp_path)
    assert meta["roc_auc"] >= 0.5
    assert meta["n_train"] >= 10
    assert meta["split"] == "time"
    assert meta["production_eligible"] is False
    assert meta["chosen_estimator"] in {"logistic_regression", "tree"}
    assert (tmp_path / "late_renewal_risk.joblib").exists()
    experiments = list((tmp_path / "experiments").glob("*.json"))
    assert experiments


def test_features_exclude_identity():
    from complydrive.ml.experiment import ALLOWED_FEATURES

    forbidden = {"phone", "full_name", "gender", "age", "driver_id"}
    assert forbidden.isdisjoint(set(ALLOWED_FEATURES))
    assert "days_before_expiry" in ALLOWED_FEATURES


def test_baseline_and_evaluation():
    renewals = pd.read_csv("data/raw/renewal_history.csv")
    assert score_baseline(renewals).between(0, 1).all()
    assert 0 <= baseline_late_probability(renewals.iloc[0]) <= 1
    report = evaluate_model_vs_baseline(renewals)
    assert "ml" in report and "baseline" in report
    assert 0 <= report["ml"]["pr_auc"] <= 1.0001


def test_choose_estimator_keeps_logistic_without_a_clear_gain():
    from complydrive.ml.experiment import choose_estimator

    scores = {
        "logistic_regression": {"recall_at_budget": 0.50, "pr_auc": 0.40},
        "tree": {"recall_at_budget": 0.53, "pr_auc": 0.40},
        "random_forest": {"recall_at_budget": 0.70, "pr_auc": 0.39},
    }
    assert choose_estimator(scores) == "logistic_regression"
    scores["hist_gradient_boosting"] = {"recall_at_budget": 0.56, "pr_auc": 0.41}
    assert choose_estimator(scores) == "hist_gradient_boosting"


def test_choose_estimator_prefers_the_simpler_tie():
    from complydrive.ml.experiment import choose_estimator

    scores = {
        "logistic_regression": {"recall_at_budget": 0.40, "pr_auc": 0.30},
        "tree": {"recall_at_budget": 0.50, "pr_auc": 0.30},
        "random_forest": {"recall_at_budget": 0.50, "pr_auc": 0.35},
    }
    assert choose_estimator(scores) == "tree"


def test_model_lab_rejects_leaked_label(tmp_path):
    from complydrive.ml.lab import run_model_lab

    renewals = pd.read_csv("data/raw/renewal_history.csv")
    report = run_model_lab(renewals, tmp_path, use_mlflow=False)
    assert report["label_is_definition"] is True
    assert report["production_eligible"] is False
    assert report["split"] == "time"
    assert "days_before_expiry" not in report["decision_time"]["features"]
    audit = {row["name"]: row for row in report["leakage_audit"]["runs"]}
    assert audit["logistic_regression"]["roc_auc"] >= 0.999
    assert all(row["rejected"] for row in report["leakage_audit"]["runs"])
    decision = {row["name"]: row for row in report["decision_time"]["runs"]}
    assert "prior_late_rule" in decision
    assert decision["tree"]["roc_auc"] < audit["tree"]["roc_auc"]
    assert decision["hist_gradient_boosting"]["pr_auc"] < 0.999
    assert report["decision_time"]["selection"]["estimator"] in {
        "logistic_regression",
        "tree",
        "random_forest",
        "hist_gradient_boosting",
    }
    assert (tmp_path / "lab_report.json").exists()
    evaluation = tmp_path / "lab_artifacts" / "decision-time" / "logistic-regression" / "evaluation"
    assert (evaluation / "confusion_matrix.json").exists()
    leaked_model = tmp_path / "lab_artifacts" / "leakage-audit" / "logistic-regression" / "model" / "model.joblib"
    assert leaked_model.exists()


def test_baseline_should_remind(reference_date):
    assert baseline_should_remind("2026-12-10", reference_date, offsets=(30, 14, 7)) is True  # 30 days
    assert baseline_should_remind("2026-11-05", reference_date) is True  # overdue
    assert baseline_should_remind("2027-06-01", reference_date) is False
