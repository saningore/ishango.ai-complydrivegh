# LinkedIn post — paste the text, then attach the images in this order

**Suggested image order (6):**
1. `07-complydrive-model-lab.png` — lead image. The lab, the closed gate, and the comparison.
2. `08-complydrive-model-lab-full.png` — leakage audit, metric table, production gate.
3. `02-mlflow-calibration.png` — MLflow comparison, including calibration error.
4. `04-mlflow-run-overview.png` — selected run, with `production_eligible: false`.
5. `05-mlflow-artifacts.png` — model card, confusion matrix, classification report.
6. `06-mlflow-model-version.png` — registry version with the `research` alias and a closed gate.

Optional extras in the same folder: `01-mlflow-decision-runs.png`, `03-mlflow-pr-auc.png`.

---

A mate in the Ishango programme, [Michael Aboagye](https://www.linkedin.com/in/michaelaboagye/), shared how MLflow pulled his Financial Inclusion experiments into one place: parameters, metrics, artifacts, and a registered model. That is the habit I wanted. I took it into **ComplyDrive GH** and added the decision that sits after the leaderboard: whether a score is allowed to touch a driver.

ComplyDrive reminds Ghana driving schools before a licence, roadworthy certificate, or insurance lapses. Staff time covers about 30% of open renewals. The useful question is who to call first, and whether that ranking is a forecast.

What the model lab now does:

- **Time split.** 90 earlier renewals train. The latest 30 test. The rows are not shuffled.
- **Five candidates on that same window.** Logistic regression, a depth-3 tree, random forest, histogram gradient boosting, and a simple prior-late rule.
- **Metrics for the decision.** Accuracy, precision, recall, F1, and ROC-AUC are logged beside PR-AUC, recall inside a 30% contact budget, and calibration error (ECE).
- **A leakage audit.** On this sample file, `was_late` is exactly “renewed after expiry.” Models that can see `days_before_expiry` score ROC-AUC 1.00. Those runs are logged, then rejected.
- **A closed production gate.** The selected candidate is registered as `complydrive_late_renewal` with a `research` alias. There is no production alias. Tags say `gate: closed` and `production_eligible: false`. Outreach stays on the 30 / 14 / 7 day calendar until 200 decision snapshots, taken before the outcome, beat that calendar on a later window.
- **Refused features.** Name, phone, gender, age, and driver id never enter the model.

On the features a school can know without being handed the outcome, logistic regression still ranks this 30-row window perfectly. I kept it only because no challenger gained 5 points of recall inside the contact budget without giving up PR-AUC. Calibration error is still 0.174. A shallow tree is less flattering on rank (PR-AUC 0.76) and better calibrated (ECE 0.054). 27% of that window was late, so a perfect accuracy score is a small-sample result, not a reason to message drivers. The prior-late rule sits at PR-AUC 0.21. Beating it here does not open the gate.

The screenshot I care about is the perfect score that stays in the lab.

Still learning. The model does not call anyone yet.

Thank you [Michael Aboagye](https://www.linkedin.com/in/michaelaboagye/) for putting the experiment-tracking lesson in public, and [Shadrack Darku](https://www.linkedin.com/in/shadrackdarku/), [Solomon Eshun](https://www.linkedin.com/in/solomon-eshun-788568317/), [Vincent Aduuna Frimpong](https://www.linkedin.com/in/vincent-frimpong/), [Oliver Angélil, PhD](https://www.linkedin.com/in/oliver-angelil/), and the [Ishango.ai](https://www.linkedin.com/company/ishango-ai/) team for the guidance.

Grateful to the programme supporters: [German Development Cooperation (GIZ)](https://www.linkedin.com/company/german-development-cooperation-giz-/), [Invest for Jobs](https://www.linkedin.com/company/invest-for-jobs-sonderinitiative-gute-beschaeftigung-fuer-sozial-gerechten-wandel/), [GIZ Ghana](https://www.linkedin.com/company/giz-ghana/), and [KfW](https://www.linkedin.com/company/kfw/).

#MachineLearning #MLOps #MLflow #IshangoAI #Python #ComplyDrive #Ghana #DataScience #MachineLearningEngineering
