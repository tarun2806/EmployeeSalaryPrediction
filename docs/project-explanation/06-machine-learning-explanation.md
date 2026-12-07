# 06 — Machine Learning Explanation

*All metrics below are quoted from `ml_results/*.json` — no values fabricated.*

## A. Datasets

| Dataset | Path | Rows×Cols | Role | Provenance |
|---|---|---|---|---|
| IBM HR Analytics | `data/raw/ibm_hr_attrition.csv` | 1,470×35 | v2-ibm training | IBM Watson Analytics **sample/fictional demo data** (per `registry.json` note) |
| Synthetic attrition | `data/raw/employee_attrition_data.csv` | 1,000×11 | legacy training | Generated synthetic demo (`datasets.py:119`) |
| Salary_Data (Kaggle demo) | `data/raw/Salary_Data.csv` | 30 rows | historical/provenance only | `phase3_audit.py:125` |
| India benchmarks | `data/raw/india_salary_benchmarks_2026_sample.csv` + `labour_bureau_wages.csv` | — | india-salary training | Fliar postings sample + labour bureau (`india_pipeline.py:417-430`) |
| Synthetic 50k | `data/synthetic/workforce_synthetic_50k.csv` | 50,000 | training augmentation | `synthetic_generator.py` output + `generation_meta.json` |
| Processed India | `data/processed/india_salary_clean.csv` (+`_rejected`, `job_taxonomy.csv`) | ~12,958 clean | india training input | `india_pipeline.clean_india` output |

**Targets:** `Attrition` (binary, standard models) + `Salary` (regression); India model: `salary_mid_inr` (annual INR, quantile targets q10/q50/q90).

**Features (standard, from `metrics_ibm.json`):** Age, Gender, Department, Job_Title, Experience, Satisfaction, Promotion — 3 categorical (Gender/Department/Job_Title → `le_*.pkl` LabelEncoders), rest numeric → `StandardScaler` (`attr_scaler`/`sal_scaler`).

**India features:** title→canonical via `job_taxonomy.csv` + `_norm_text`, experience band, city bucket, industry bucket, seniority level (`india_common.SENIORITY_LEVELS`, `EXP_BAND_MID_YEARS`).

## B. Training pipeline

`ml/train_eval.py` (standard/legacy+v2):
1. `datasets.py` loaders → DataFrames, quality reports.
2. `train_test_split(test_size=0.2, random_state=42)` (`metrics_ibm.json`).
3. `StandardScaler().fit(Xtr)` → `attr_scaler`, `sal_scaler`; LabelEncoders for categoricals.
4. Model selection via cross-validation comparison (LogReg/RF/GBM variants — `metrics_ibm.json.cv` block).
5. Winners: `GradientBoostingClassifier` (attrition) + `GradientBoostingRegressor` (salary), `RANDOM_STATE` fixed.
6. Serialize: `joblib.dump` → `models/v2/*.pkl` + `meta.json` (`train_eval.py:279`).

`ml/india_pipeline.py` (india):
1. `load_india()` → `clean_india()` (rejects with reasons → `_rejected.csv`) → `job_taxonomy.csv`.
2. Quantile regressors q10/q50/q90 (`GradientBoostingRegressor(loss="quantile")`) → `salary_q*.pkl`.
3. `write_preprocess_artifact` → `preprocess.json`; interval calibration → `calibration.json` (conformal, target ~80% coverage).
4. Evidence JSONs → `ml_results/`.

## C. Registered models (`models/registry.json`)

| Version | dir | kind | Status |
|---|---|---|---|
| `legacy` | `models/` (root pkls) | standard | Rollback + **pytest default** (`conftest.py:40`) |
| `v2-ibm` | `models/v2/` | standard | **`"active"`** in registry.json |
| `india-salary` | `models/india_candidate/` | india_salary | Alternate; live on Vercel via `ESPS_MODEL_VERSION=india-salary` |

Runtime selection: `ESPS_MODEL_VERSION` env > `registry.json.active` (`registry.active_models_dir()`). `load_all()` joblib-loads 7 pkls for `standard`, or calls `india_infer._load()` for `india_salary`.

**Legacy honesty note:** `legacy_meta.json` + `phase3_legacy_eval.json` document that the legacy salary model has ~zero holdout skill — kept for compatibility, not quality.

## D. Prediction mathematics

**Standard path** (`prediction._predict_row`):
1. `_encode_row(clean)` → dict of features; categoricals via `le_gender/le_dept/le_title.transform`, numerics assembled.
2. `attr_scaler.transform(X)` → `attr_model.predict_proba(X)[0][1]` = attrition risk ∈ [0,1].
3. `sal_scaler.transform(X)` → `sal_model.predict(X)` = salary point estimate.
4. `shap.TreeExplainer(attr_model).shap_values(...)` → top contributing features for explanation.
5. Salary unit/period normalization via `salary_utils` (`to_annual`, `to_monthly`, `money_out` — `Decimal`-safe).

**India path** (`india_infer.predict_salary`):
1. `resolve_title(title)` → canonical title + job_family via taxonomy (`MIN_TITLE_SUPPORT=5` filter).
2. Feature vector: exp band mid-year (`EXP_BAND_MID_YEARS`), seniority bucket, city/industry buckets.
3. Three `GradientBoostingRegressor(quantile)` models → q10/q50/q90 → `salary_p10/p50/p90`.
4. Conformal calibration from `calibration.json` widens interval to honest coverage (measured 84.6% on temporal holdout vs 80% target — see `interval_validation.json`, surfaced at `/api/model`).
5. Output `salary_annual_inr` (q50) + range; `salary_unit="inr_annual"`.

**Interval honesty:** these are **quantile-regression estimates + split-conformal calibration** — genuine prediction intervals, *not* confidence intervals. The API `range_note` says exactly this.

## E. Evaluation (from `ml_results/`)

- `metrics_ibm.json`: attrition CV block — e.g., LogisticRegression cv_accuracy 0.8401, cv_f1 0.0505, cv_roc_auc 0.7004 (class imbalance: high accuracy, low F1 — honest reporting). Salary metrics in same file (see file for exact MAE/RMSE/R² per model).
- `metrics_synthetic.json`: synthetic dataset metrics (signal ~noise, documented).
- `phase3_legacy_eval.json`: legacy honest evaluation (~zero skill).
- `phase3_interval_calibration.json` + `interval_validation.json`: coverage measurements.
- `india_model_comparison.json`, `phase3_india_comparison_{time,random}.json`: India model temporal vs random split comparison.

**Metric meanings:** MAE = average absolute error in salary units; RMSE = square-root mean squared error (punishes large misses); R² = fraction of variance explained (1.0 perfect, 0 = predicting the mean, negative = worse than mean). For attrition: ROC-AUC = ranking quality (0.5=random, 1.0=perfect); F1 = harmonic mean of precision/recall (low F1 + high accuracy = severe class imbalance).

**What metrics do NOT mean:** they measure fit on the *training distribution* (IBM sample is fictional; India sample is one job board's postings). They do not guarantee real-world offer accuracy.

## F. Artifact management

- **Files:** `models/{registry.json, SHA256SUMS, SHA256SUMS.sig, release.pub}` + per-version pkls/meta.
- **Integrity:** `_verify_model_manifest()` (`registry.py:71`) — if `SHA256SUMS` exists, every listed file's SHA-256 must match *before any pickle loads*; if `.sig`+`release.pub` exist, Ed25519 signature on the manifest verifies *first* (`ml/artifact_signing.py` via openssl). Fail-closed: any mismatch/missing/path-escape → `load_all()` returns False → routes 503.
- **Why protected:** pickle deserialization is arbitrary-code-execution-capable; the checksum+signature chain is the only thing making `joblib.load` of repo artifacts safe. Deleting/modifying any artifact breaks the manifest → app won't boot models. This is why the ML asset audit found **zero safe deletions**.
- **Release process:** retrain → write artifacts → regenerate `SHA256SUMS` → sign with Ed25519 private key (owner-held, see `docs/release/MODEL_ARTIFACT_SIGNING.md`) → update `registry.json`.
