# Model Comparison Report

All numbers from executed experiments:
`ml_results/phase3_india_comparison_time.json` (temporal holdout — **primary**),
`ml_results/phase3_india_comparison_random.json` (legacy random split —
comparison only), `ml_results/india_model_comparison.json` (pre-Phase-3 run),
`ml_results/phase3_legacy_eval.json` (synthetic), `ml_results/metrics_ibm.json`
(IBM/v2).

## India dataset — temporal holdout (n_test = 2,234, last ~20% by posted_month)

| Model | CV MAE (₹) | Holdout MAE (₹) | RMSE (₹) | R² | MedAE (₹) |
|---|---|---|---|---|---|
| median_global (baseline) | — | 754,861 | 1,294,613 | −0.069 | 400,000 |
| median_family (baseline) | — | 717,698 | 1,267,660 | −0.025 | 350,000 |
| Ridge | — | 683,236 | 986,271 | 0.380 | 515,922 |
| RandomForest | — | 478,241 | 839,600 | 0.550 | 189,771 |
| ExtraTrees | — | 487,265 | 857,530 | 0.531 | 193,527 |
| HistGradientBoosting | — | 470,344 | 829,457 | 0.561 | 188,854 |
| **GradientBoosting** | — | **471,463** | **826,891** | **0.564** | 202,451 |

CV MAE values are in the JSON (per-model `cv_mae`); selection used CV on the
train split only. `best_model` recorded: **GradientBoosting** (lowest CV MAE).

### Random split (legacy, for comparison — leaks temporal ordering)

| Model | Holdout MAE (₹) | R² |
|---|---|---|
| GradientBoosting | 422,342 | 0.516 |
| HistGradientBoosting | 420,067 | 0.523 |
| RandomForest | 428,828 | 0.486 |

Random split inflates apparent skill by ~10% MAE vs the honest temporal split
(`phase3_split_comparison.json`). Model *ranking* is stable across splits —
the fix changes the reported numbers, not the winner.

## Deployed artifacts vs evaluation models

- Deployed India inference uses **quantile** HistGB models (q10/q50/q90)
  trained on 100% of clean data for range output; the point estimate is q50.
- The comparison above evaluates squared-error point models on the temporal
  holdout — it measures expected skill of the feature set + algorithm family,
  which is what `meta.json` now reports (temporal metrics).

## Legacy (synthetic attrition) — honest result

| Model | Holdout MAE | R² |
|---|---|---|
| GradientBoosting (deployed config) | 18,920 | **−0.152** |
| RandomForest | 18,453 | −0.046 |
| median_baseline | 18,444 | −0.003 |

Every model is at or below the median baseline — **the synthetic features
carry no usable salary signal**. The deployed legacy model is retained for
API compatibility but is documented as non-predictive; `legacy_meta.json`
records these metrics and caveats explicitly.

## IBM/v2

Pre-existing honest holdout metrics in `ml_results/metrics_ibm.json`
(train-only preprocessing verified); artifact hashes recorded in
`phase3_v2_integrity.json`. Not retrained this phase.

## Selection justification

- India: GradientBoosting/HistGB are within noise of each other on temporal
  holdout (MAE 470–471k, R² ~0.56); tree ensembles dominate linear/baselines
  by ~30–40% MAE. Deployed quantile-GB family is consistent with this result.
- No model was selected on R² alone; MAE (₹) is the primary criterion.
