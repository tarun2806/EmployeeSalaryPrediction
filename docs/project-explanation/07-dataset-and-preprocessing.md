# 07 — Dataset & Preprocessing

## Dataset inventory (verified paths + consumers)

| File | Consumer | Purpose |
|---|---|---|
| `data/raw/ibm_hr_attrition.csv` | `ml/datasets.py:19` (`IBM_CSV`) | v2-ibm train/eval |
| `data/raw/employee_attrition_data.csv` | `ml/datasets.py:18`, `ml/india_pipeline.py:26` | legacy train + india attrition reference |
| `data/raw/india_salary_benchmarks_2026_sample.csv` | `india_pipeline` provenance | india-salary source |
| `data/raw/labour_bureau_wages.csv` | `india_pipeline` provenance | india-salary source |
| `data/raw/Salary_Data.csv` | `phase3_audit.py:125` only | historical provenance (30 rows) |
| `data/processed/india_salary_clean.csv` | `phase3_audit.py` ×3, `test_ml_reliability.py` ×3, `synthetic_generator.py:14` | cleaned india training set |
| `data/processed/india_salary_rejected.csv` | write-only (`india_pipeline.py:438`) | rejection audit trail |
| `data/processed/job_taxonomy.csv` | `test_india_pipeline.py:42` | canonical title taxonomy (unsigned twin of signed artifact) |
| `data/synthetic/workforce_synthetic_50k.csv` + `generation_meta.json` | `datasets.py`, `train_eval` | synthetic augmentation |

**Not duplicates:** `employee_attrition_data.csv` (1,000×11, md5 `bfc7…`) vs `ibm_hr_attrition.csv` (1,470×35, md5 `f82d…`) — different shape/provenance, both consumed.

## Preprocessing — standard models (`ml/datasets.py`, `train_eval.py`)

1. **Load** CSV → pandas DataFrame; `quality_report()` computes rows/cols/missing/dtypes.
2. **Map** raw columns → canonical feature names; derive `Experience`, `Satisfaction`, `Promotion` etc.
3. **Encode categoricals** — `Gender`, `Department`, `Job_Title` → `LabelEncoder` (`le_gender/le_dept/le_title.pkl`).
4. **Scale numerics** — `StandardScaler` → `attr_scaler.pkl`, `sal_scaler.pkl` (separate scalers for the two targets).
5. **Split** — `train_test_split(test_size=0.2, random_state=42)`.

## Preprocessing — India model (`ml/india_pipeline.py` + `india_common.py`)

1. `load_india()` merges benchmark + labour-bureau sources.
2. `clean_india(df)` → `(clean, rejected)`: filters impossible salaries, normalizes titles via `_norm_text` (alias table), requires `MIN_TITLE_SUPPORT=5` observations per canonical title, buckets experience (`EXP_BAND_MID_YEARS`), assigns seniority (`SENIORITY_LEVELS`), city/industry buckets (`TOP_CITIES=40`, `TOP_INDUSTRIES=15`, else "Other").
3. Outputs: `india_salary_clean.csv`, `india_salary_rejected.csv`, `job_taxonomy.csv` → `data/processed/`.
4. `write_preprocess_artifact` → `models/india_candidate/preprocess.json` (feature contract the inference side must match byte-for-byte — this is why `india_common.py` exists).

## Feature engineering highlights

- **Job-title canonicalization** — the single most important india feature; raw titles ("SDE I", "Software Developer") map to canonical families via taxonomy + support threshold.
- **Experience bands** — raw years → mid-year representative per band (smoothing).
- **Seniority buckets** — derived from experience band.
- **City/industry bucketing** — top-N + "Other" to bound cardinality.
- **Salary target** — `salary_mid_inr` annual INR; quantile targets q10/q50/q90 for interval output.

## Data quality evidence

`ml_results/dataset_quality.json` + `phase3_dataset_audit.json` record per-dataset sha256, row counts, missing-value rates, and the "byte-identical copy" provenance notes (`phase3_audit.py`). `test_india_pipeline.py` asserts `dataset_quality.json` sha256s still match current files — **the tests verify the data hasn't drifted**.
