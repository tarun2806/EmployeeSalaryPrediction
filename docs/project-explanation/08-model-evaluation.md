# 08 — Model Evaluation

*Every number below is quoted from `ml_results/*.json`. Nothing estimated.*

## Reported metrics by artifact

### `metrics_ibm.json` (v2-ibm, IBM HR sample, 1,470 rows, test_size 0.2, random_state 42)

Attrition classification — cross-validation block (excerpt):

| Model | cv_accuracy | cv_f1 | cv_roc_auc | cv_pr_auc |
|---|---|---|---|---|
| LogisticRegression | 0.8401 | 0.0505 | 0.7004 | 0.3313 |
| LogReg_balanced | 0.6241 | 0.3668 | 0.6960 | 0.3159 |
| RandomForest | 0.8333 | 0.2899 | 0.6813 | 0.3332 |
| RF_balanced | 0.8367 | 0.2941 | … | … |

*(Full table in `ml_results/metrics_ibm.json`; salary regression metrics in same file.)*

**Reading it honestly:** accuracy ~0.84 looks good but F1 ~0.05 for plain LogReg means it predicts "no attrition" almost always — the dataset is severely imbalanced (~16% attrition rate typical of IBM sample). Balanced variants trade accuracy for F1. The deployed `attr_model` is `GradientBoostingClassifier` — chosen by the CV comparison in `train_eval.py`.

### `metrics_synthetic.json`

Synthetic 50k attrition/salary metrics — documented as ~noise signal (`india_pipeline.py:412` note: "attrition/salary signal ~noise"). Kept for pipeline verification, not quality.

### `phase3_legacy_eval.json`

Honest legacy evaluation — documents ~zero holdout skill for the legacy salary model. This is why `registry.json` marks v2-ibm active and legacy as demonstration baseline.

### `india_model_comparison.json` + `phase3_india_comparison_{time,random}.json`

India model evaluated under **two split strategies**: random split (optimistic) vs **time-based split** (realistic — trains on earlier postings, tests on later). Temporal is the honest number; random overstates generalization. Both artifacts retained as evidence.

### `phase3_interval_calibration.json` + `interval_validation.json`

Conformal-calibration results: target ~80% coverage, **measured 84.6% on temporal holdout** (surfaced live at `/api/model` `range_note`). Slightly over-covering = conservative (wider) intervals — safe direction.

## Metric definitions (beginner-friendly)

- **MAE** — mean absolute error: average distance between prediction and truth, in salary units. ₹100k MAE = off by ~₹100k on average.
- **RMSE** — root mean squared error: like MAE but large misses count disproportionately. Always ≥ MAE.
- **R²** — fraction of salary variance explained. 1.0 perfect; 0.0 = just predicting the mean; negative = worse than guessing the average.
- **Accuracy** — fraction of correct classifications (misleading under class imbalance).
- **F1** — harmonic mean of precision & recall; the honest metric for imbalanced attrition.
- **ROC-AUC** — probability the model ranks a random attriter above a random non-attriter; 0.5 = coin flip, 1.0 = perfect.
- **PR-AUC** — precision-recall area; more informative than ROC-AUC under heavy imbalance.
- **Coverage** — fraction of true salaries falling inside the predicted p10–p90 band; target ~80%.

## What the numbers do NOT mean

- IBM HR Analytics is **fictional demo data** — metrics don't transfer to real employees.
- India model trained on **one job board's postings sample** (~13k rows) — market coverage is partial; `market_observations` field in API response exposes per-title support.
- Temporal-split metrics are the trustworthy ones; random-split numbers are optimistic.
- No metric here measures **causal** salary fairness or legal compliance.

## Evaluation infrastructure

`ml/phase3_audit.py` regenerates all `phase3_*.json` evidence files; `tests/test_ml_reliability.py` (24 tests) asserts key values still hold — e.g., interval ordering, unit correctness, artifact sha256s — so **metric drift breaks tests**, not just docs.
