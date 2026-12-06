# Phase 3 Audit — ML Reliability, Data Leakage & Model Validation

Scope: full audit of the salary-prediction ML surface — datasets, training,
evaluation, intervals, artifacts, and inference — for both model families
(`legacy`/`v2-ibm` standard models and `india-salary` quantile models).

All metrics below come from executed experiments; raw outputs are in
`ml_results/phase3_*.json` and `ml_results/interval_validation.json`.
Reproduce with `python -m ml.phase3_audit` (see script docstring).

## Headline findings

| # | Finding | Severity | Resolution |
|---|---------|----------|------------|
| 1 | India evaluation used a **random 80/20 split** on temporally-ordered data (`posted_month` 2024-01→2026-06). Random split is ~10% optimistic on MAE (e.g. GBM 422k vs 471k). | High | `evaluate_models(split="time")` now defaults to a chronological holdout (last ~20% by `posted_month`); random kept as `split="random"` for comparison only. |
| 2 | `city_bucket`/`industry_bucket` top-N lists were fit on the **full dataset** before splitting — feature-selection leakage. | Medium | `_rebucket_train_only()` recomputes buckets on train rows only inside `evaluate_models`. |
| 3 | Deployed India quantile p10–p90 bounds covered only **57.3%** of the temporal holdout (target 80%) — badly miscalibrated out-of-time. | High | Split-conformal calibration implemented: nonconformity quantile `d=₹308,970` persisted in `models/india_candidate/calibration.json`; inference widens bounds accordingly → measured **84.6%** coverage. |
| 4 | Deployed quantile models were trained on 100% of clean data — the old eval holdout was inside training data. Honest temporal metrics now recorded in `meta.json`. | Medium | Documented; metrics corrected to temporal-split values. Retraining on a leak-free split deferred (would change deployed artifacts — needs explicit approval). |
| 5 | `models/india_candidate/preprocess.json` had **no generator in the repo** — committed artifact only. | Medium | `india_pipeline.write_preprocess_artifact()` added; reproduces identical bucket membership (ordering may differ by pandas version; inference uses sets). |
| 6 | Synthetic attrition dataset's `Salary` target has **ambiguous currency/period**; legacy meta previously claimed `inr_monthly`. | Medium | `legacy_meta.json` now declares `monthly_income_dataset_currency` / `annual_unspecified_currency` honestly; holdout R² ≈ 0 documented — the model explains ~nothing beyond the mean on this data. |
| 7 | `models/SHA256SUMS` did not cover `job_taxonomy.csv`, `legacy_meta.json`, `preprocess.json` consumers' inputs, or `calibration.json`. | Medium | Manifest regenerated — 24 artifacts, all inference inputs covered. |
| 8 | IBM HR dataset has 55 duplicate-feature rows and no employee IDs — group leakage cannot be fully ruled out. | Low | Documented; rows treated as independent job records. |

## What was verified clean

- IBM/v2 pipeline: encoders/scalers fit on train only; honest holdout metrics
  already recorded; unseen categories raise (guarded upstream).
- No target-derived features in either pipeline; feature lists audited
  (see TRAINING_VALIDATION_METHODOLOGY.md).
- Inference paths (single, India, bulk, scenario) share one preprocessing
  implementation; NaN/inf guards in place (Phase 2/3 tests).
- All model artifacts hash-verified at load; tampering fails closed.

## Documents in this directory

1. `PHASE_3_AUDIT.md` — this file
2. `DATASET_QUALITY_REPORT.md`
3. `DATA_LEAKAGE_AUDIT.md`
4. `TRAINING_VALIDATION_METHODOLOGY.md`
5. `MODEL_COMPARISON_REPORT.md`
6. `MODEL_ERROR_ANALYSIS.md`
7. `PREDICTION_INTERVAL_CALIBRATION.md`
8. `MODEL_VERSIONING_AND_INTEGRITY.md`
9. `PHASE_3_TEST_REPORT.md`
10. `PHASE_3_REMAINING_ISSUES.md`
