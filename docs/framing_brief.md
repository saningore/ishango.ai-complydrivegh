# ComplyDrive GH — Problem Framing & Success Metrics

**Author:** Samuel Amidini Aningore  
**Date:** 25 November 2026  
**Status:** Phase 0 framing (implementation baseline)

## 1. Business goal

**Ideal outcome:** Driving schools renew licences, roadworthy certificates, and insurance on time, at a cost lower than fines, downtime, and lost instruction days.

**Decision supported:** Each week, school admins choose which drivers/vehicles get reminder outreach and renewal support, using risk scores within a limited staff/SMS budget.

**Performance gap:** Without systematic tracking, schools discover overdues late. Target: cut overdue document count by **≥30% within 90 days** for pilot schools vs a matched period with no ComplyDrive reminders.

**Stakeholders:** School owners, instructors/drivers, compliance officers; DVLA/NRSA as authoritative sources (not customers); insurers/brokers as partners.

## 2. ML formulation

| Decision question | ML task | Target | Trade-off |
|---|---|---|---|
| Who is likely to renew late? | Binary classification | `was_late` | Fast; needs history |
| Who to contact first this week? | Ranking / recall@k | Risk score | Matches SMS budget |

**Chosen formulation:** Binary late-renewal risk with ranked outreach.  
**Baseline (must beat):** Rule — remind everyone at 30/14/7 days before expiry (`baseline_reminder_rule`).

**Kill criterion:** If the model does not beat the baseline on holdout PR-AUC / recall@k, ship the baseline rule and keep ML as research.

## 3. Success metrics

- **Business:** ≥30% fewer overdues in 90 days; net reminder cost < fine/downtime avoided.
- **Model:** Beat baseline recall@budget; PR-AUC preferred under imbalance; calibration checked.
- **Knowledge assistant:** ≥90% answers cite approved sources; 0 invented official fees on eval set.

## 4. Constraints and risks

- **Explainability:** Staff must understand why a driver is high risk.
- **Authority:** Only human-approved knowledge may be cited as official.
- **PII:** Driver phones/names stay school-scoped; no public scrape of personal data.
- **Ingestion:** Prefer curated official pages/PDFs; social = change alerts only.
- **Risks:** Stale fees, scraper breakage, overfit on tiny history — mitigate with review queue, fixtures, baselines.

## 5. Data feasibility (GO with caveats)

| Dimension | Finding |
|---|---|
| OPS labels | Renewal history available; expand via school imports |
| Public knowledge | DVLA/NRSA/NIC pages + fixtures for offline ingest |
| Class balance | Late renewals minority — use class_weight / PR metrics |
| Leakage | Do not use post-outcome fields as features |

**Verdict: GO** for OPS + curated knowledge + baseline-first ML. NO-GO for treating unreviewed social posts as legal authority.
