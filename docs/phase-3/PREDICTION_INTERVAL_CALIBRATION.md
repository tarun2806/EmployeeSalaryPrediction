# Prediction Interval Calibration

Source: `ml_results/phase3_interval_calibration.json`,
`ml_results/interval_validation.json`. Experiment:
`india_interval_experiment()` in `ml/phase3_audit.py`.

## What the intervals are

India inference returns p10/p50/p90 from three
`HistGradientBoostingRegressor(loss="quantile")` models — **quantile
regression outputs**, i.e. estimated conditional quantiles of the *posted
salary midpoint* distribution, not confidence intervals and not prediction
intervals with guaranteed coverage.

## Measured calibration (temporal holdout, n=2,234)

| Method | Coverage | Mean width (₹) |
|---|---|---|
| Raw p10–p90 quantile models | **57.3%** (target 80%) | 818,016 |
| + split-conformal (abs nonconformity) | **84.6%** | 1,435,955 |
| + split-conformal (normalized) | 82.8% | 1,457,665 |
| Posting's own advertised min–max (reference, NOT a model) | 100% | 463,990 |

- Calibration protocol: quantile models trained on earlier 70% of train;
  nonconformity scores on latest 30% of train (n_cal=2,681); adjustment
  `d_abs = ₹308,970`; evaluated once on the untouched temporal holdout.
- Raw quantile bounds under-cover badly out-of-time (57% vs 80% target) —
  quantile regression alone is not calibrated under temporal drift.
- Conformal widening achieves 84.6% ≥ 80% target at ~1.76× width.
  Normalized conformal is not better here (82.8%, wider) — abs chosen.
- Interval ordering violations: 0.

## Deployment

`models/india_candidate/calibration.json` persists
`adjustment_inr=308970` + full provenance/caveats. `india_infer.predict_salary`
applies `lo = max(q10 − d, 0)`, `hi = q90 + d` (median clamped inside).
`/api/model` reports `interval.type = "quantile_models_p10_p90_conformal"`,
target coverage 0.8, measured holdout coverage, and the adjustment.
User-facing `range_note` states: *"p10-p90 quantile estimates with
split-conformal calibration (target ~80% coverage, measured 84.6% on
temporal holdout); not a confidence interval."*

## Group calibration (conformal bounds, groups n≥threshold)

All job families with n≥50 cover within (0.5, 1.0): worst `finance` 0.689,
best `marketing` 0.924. Experience bands mostly ≥0.6 except `11-15 yrs`
(0.339, n=59 — small-sample caveat) and seniority `director` (0.365, n=52).
Conformal guarantees are marginal, not conditional — subgroup undercoverage
at the tails is expected and documented.

## Honest limitations

- The constant `d` was derived from quantile models trained on 70% of train;
  deployed q-models trained on 100% — approximation, direction of bias
  unknown (documented in calibration.json caveats).
- Exchangeability assumption is violated by temporal drift; measured
  coverage (84.6%) is the honest number, not the nominal 80%.
- Coverage is for *posted salary midpoints* in the sample — not offers,
  not individual salaries. Never presented as a guarantee.
