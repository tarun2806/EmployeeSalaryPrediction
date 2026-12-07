# IP-04 — Machine Learning Questions (Q&A)

## Concepts

**Q: What ML models does the project use?**
Three registered versions: `legacy` + `v2-ibm` (standard: GradientBoostingClassifier for attrition + GradientBoostingRegressor for salary) and `india-salary` (three GradientBoostingRegressor quantile models q10/q50/q90). `models/registry.json`.

**Q: How does the app choose which model to run?**
`registry.active_models_dir()`: `ESPS_MODEL_VERSION` env > `registry.json.active`. `load_all()` joblib-loads artifacts once; `prediction._predict_row`/`india_infer` dispatch on `models["_kind"]`.

**Q: What is a quantile regression and why used?**
Predicts conditional quantiles (q10/q50/q90) instead of just the mean — gives a salary *range* (p10–p90) not a point. India model uses `GradientBoostingRegressor(loss="quantile", alpha=...)`. This is genuine interval estimation.

**Q: What is conformal prediction / calibration here?**
`calibration.json` in `india_candidate` holds split-conformal adjustments so the p10–p90 band achieves ~80% coverage (measured 84.6% on temporal holdout). It's honest uncertainty, not a confidence interval — the API `range_note` says so.

**Q: What is SHAP and where used?**
`shap.TreeExplainer(attr_model).shap_values(...)` in `prediction._shap_explanation` — per-prediction feature contributions for the attrition model, shown in UI.

**Q: What encoding/scaling is used?**
Categoricals (Gender/Department/Job_Title) → `LabelEncoder` (`le_*.pkl`); numerics → `StandardScaler` (`attr_scaler`/`sal_scaler`). India model uses taxonomy buckets instead of label encoders.

**Q: How are models serialized?**
`joblib.dump` → `.pkl` artifacts in `models/`; `meta.json`/`preprocess.json`/`calibration.json` hold contracts. `joblib.load` at runtime after integrity verification.

## Evaluation

**Q: What metrics are reported?**
From `ml_results/`: MAE, RMSE, R² (salary regression); accuracy, F1, ROC-AUC, PR-AUC (attrition CV); coverage % (interval calibration). Exact values in `metrics_ibm.json`, `metrics_synthetic.json`, `phase3_*.json`.

**Q: Why is attrition F1 low but accuracy high?**
Class imbalance (~16% attrition). Plain LogReg predicts "no" almost always → high accuracy, F1 ~0.05. Balanced variants trade accuracy for F1. Documented honestly in `metrics_ibm.json`.

**Q: Random vs time-based split — why both?**
`phase3_india_comparison_{random,time}.json`: random split is optimistic (same-period leakage); temporal split (train earlier, test later) is realistic for a job market that drifts. Temporal is the honest number.

**Q: What does R² mean here?**
Fraction of salary variance explained. 1.0 perfect, 0 = predicting mean, negative = worse than mean. See `metrics_*.json` for actual values.

**Q: How is data leakage prevented?**
`phase3_audit.py` + `test_ml_reliability.py` check for leakage; scalers/encoders fit on train only (`train_eval.py`); `MIN_TITLE_SUPPORT=5` prevents rare-title overfit; temporal holdout for india.

## Pipeline & features

**Q: What features does the standard model use?**
Age, Gender, Department, Job_Title, Experience, Satisfaction, Promotion (`metrics_ibm.json.features`).

**Q: What features does the India model use?**
Canonical job title→family, experience band (mid-year), seniority, city bucket, industry bucket (`india_common.py` constants, `preprocess.json` contract).

**Q: How is job-title canonicalization done?**
`india_infer.resolve_title` → `_norm_text` alias normalization → `job_taxonomy.csv` lookup; titles need `MIN_TITLE_SUPPORT=5` observations else unsupported → API 422.

**Q: How are salary units handled?**
`salary_utils.py`: `to_annual`/`to_monthly`/`money_out`/`period_of_salary_unit`/`currency_symbol` — standard models report dataset units honestly (legacy = annual-unspecified, v2 = monthly USD); India = `inr_annual`. Frontend `salaryUnitLabel` renders correctly per unit.

**Q: Why three quantile models instead of one?**
Separate q10/q50/q90 regressors give a distribution-free-ish interval; q50 is the point estimate, q10/q90 the band. Simpler and more robust than distributional assumptions.

**Q: What happens with an unseen job title?**
Standard: LabelEncoder may fail → validation/422. India: `resolve_title` returns unsupported → `predict_salary` raises → route returns 422 (`test_app_india_unsupported_title` asserts Astronaut→422).

## Artifact & integrity

**Q: Why can't model files be casually deleted?**
Every file under `models/` is in `SHA256SUMS`; `_verify_model_manifest` fails closed → `load_all()` returns False → routes 503. Plus Ed25519 signature on the manifest. Pickle is RCE-capable — the chain is the only safe-guard.

**Q: How is a new model version released?**
Retrain → write artifacts → regenerate `SHA256SUMS` → sign with Ed25519 private key → update `registry.json` → deploy. `docs/release/MODEL_ARTIFACT_SIGNING.md` documents custody.

**Q: What is `models/_version`?**
`load_all` sets `models["_version"]` — cache key so repeat calls skip reload if same version active.
