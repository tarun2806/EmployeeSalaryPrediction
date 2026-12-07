# Training & Validation Methodology

## Split strategy

### India dataset — chronological (temporal) holdout

The dataset has reliable timestamps (`posted_month`, 2024-01 → 2026-06, 30
months, 11,172 clean rows). Per Phase 3 rules, a chronological split is used:

- **Train**: earliest ~80% by `posted_month` (n=8,938)
- **Test**: latest ~20% (n=2,234) — strictly later observations
- Category buckets (`city_bucket`, `industry_bucket` top-N) are fit on
  **train rows only** (`_rebucket_train_only`).
- Rationale: predicting past salaries from future data is not the deployment
  scenario; temporal holdout measures real forward-looking performance and
  exposes drift (measured: ~10% MAE optimism under random split).

### IBM / legacy datasets — random holdout

No timestamps exist. `train_test_split(test_size=0.2, random_state=42)` with
all preprocessing fit on train only. No repeated entities are identifiable
(IBM has no employee IDs; synthetic has none) — plain random split is the
defensible choice; group splitting is not applicable.

## Model selection

- **India**: 5-fold CV (`KFold(shuffle=True, random_state=42)`) on the train
  split for model selection; the temporal holdout is **never** used for
  selection or tuning — it is reported once as final-test evidence.
  Candidates: median baselines, Ridge, RandomForest, ExtraTrees,
  HistGradientBoosting, GradientBoosting. Deployed quantile models are
  `HistGradientBoostingRegressor(loss="quantile")` at q ∈ {0.1, 0.5, 0.9}.
- **IBM/legacy**: same candidate family via `ml/train_eval.py`; v2 deployed
  artifacts recorded in `models/registry.json` (`v2-ibm` active).

## Metrics

MAE, RMSE, R², median absolute error, mean absolute percentage error
(guarded: `max(y,1)` denominator — MAPE is reported but not used for
selection; near-zero targets make it unstable). Selection prioritizes MAE
(actual salary-error magnitude), not R² alone.

## Interval methodology

Quantile regression (p10/p50/p90) + **split-conformal calibration**:
- Calibration = latest 30% of the *train* split; quantile models refit on
  the earlier 70% (`india_interval_experiment` in `ml/phase3_audit.py`).
- Nonconformity score `s = max(q10 − y, y − q90, 0)`; adjustment `d` =
  ⌈(1−α)(n+1)/n⌉-th quantile of calibration scores, α = 0.2.
- Final evaluation on the untouched temporal holdout — calibration and test
  are strictly separated; the test set is never used for calibration.
- Deployed inference applies the persisted constant
  (`models/india_candidate/calibration.json`, `adjustment_inr=308970`).

## Reproducibility

- `RANDOM_STATE = 42` everywhere; fixed CV seeds.
- Dataset + taxonomy SHA-256 fingerprints persisted in
  `models/india_candidate/preprocess.json` and `meta.json`.
- `ml/phase3_audit.py` regenerates every `ml_results/phase3_*.json`.
- Caveat: deployed quantile pkls were trained on 100% of clean data (pre-Phase-3
  behavior); a future retrain should adopt the temporal split end-to-end.
