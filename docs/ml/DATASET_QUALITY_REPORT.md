# Dataset Quality Report

Sources: `ml_results/phase3_dataset_audit.json`, `ml_results/dataset_quality.json`,
`ml_results/source_provenance.json`. Fingerprints are SHA-256 of the source files.

## Inventory

| Dataset | File | Rows | Role | Fingerprint (prefix) |
|---|---|---|---|---|
| India salary benchmarks | `data/raw/india_salary_benchmarks_2026_sample.csv` | 12,958 raw → **11,172 clean** | Deployed `india-salary` model | `7c41cdb2…` |
| IBM HR attrition | `data/raw/ibm_hr_attrition.csv` | 1,470 | Deployed `v2-ibm` model | `e9f55fbf…` |
| Synthetic attrition | `data/raw/employee_attrition_data.csv` | 1,000 | Deployed `legacy` model | `2f3e4f51…` |
| Workforce synthetic 50k | (generated) | 50,000 | Tests/calibration only — **not** a model input | — |
| `Salary_Data.csv` | repo root | 30 | Orphan — no code references it | — |
| Labour Bureau wages | `data/raw/labour_bureau_wages.csv` | sector-level | Reference only, not trained on | — |

## India dataset (primary model)

- **Target**: `salary_mid_inr` — derived midpoint of posted `salary_min_inr` /
  `salary_max_inr`. **Annual INR** (explicit `_inr` columns; verified range
  ₹51k–₹8M after cleaning — consistent with annual, not monthly).
- **Temporal**: `posted_month` 2024-01 → 2026-06 (30 months). Postings skew to
  2026-05/06 (3,476 rows) — the most recent ~20% forms the temporal holdout.
- **Cleaning**: 1,786 rows rejected, every rejection reason-counted
  (missing experience_band 880, missing city 309, min≥max 266, missing
  min/max 245, above ₹8M cap 57, below ₹50k floor 29). 0 duplicate postings
  after exact + near-duplicate (salary-bucket) detection.
- **Missing values**: required-field rejections above; no silent drops.
- **Features used**: `job_family`, `seniority`, `exp_mid_years`,
  `city_bucket`, `industry_bucket`, `posted_year` — 6 features, 5 categorical.
  No IDs, names, company, or target-derived columns.
- **Provenance**: Fliar job-posting salary sample (India). Real market
  observations — **a sample, not a census**; salaries are advertised posting
  ranges, not accepted offers or earnings. This is a known sampling bias:
  postings ≠ realized compensation, and coverage skews to roles/cities that
  post salaries publicly.
- **Supported titles**: 171 canonical titles in taxonomy; titles with <5
  observations are rejected at inference (`MIN_TITLE_SUPPORT`).

## IBM HR attrition (v2 model)

- **Target**: `MonthlyIncome` — monthly, dataset currency (USD per IBM dataset
  documentation). App labels it `monthly_income_dataset_currency` — **the
  currency is not INR**; predictions are in dataset currency units.
- 1,470 rows, 35 columns, 0 missing cells, 0 exact duplicate rows.
- **55 rows share identical feature vectors** (duplicate-feature rows) —
  potential near-duplicates; no employee IDs exist so group leakage cannot be
  fully ruled out. Treated as independent records; documented limitation.
- No timestamps → random split is the defensible methodology (see
  TRAINING_VALIDATION_METHODOLOGY.md).
- Provenance: IBM Watson Analytics sample — fictional data created by IBM
  data scientists for demonstration.

## Synthetic attrition (legacy model)

- **Target**: `Salary` — **AMBIGUOUS currency and period**. The source is a
  synthetic demo dataset with no documented units. The app previously labeled
  output `inr_monthly`; corrected to `annual_unspecified_currency` /
  `monthly_income_dataset_currency` in `legacy_meta.json`.
- 1,000 rows, 11 columns, 0 missing, 0 duplicates; balanced attrition label.
- **Critical honesty finding**: holdout R² ≈ 0 or negative for every regressor
  (GBM −0.15, RF −0.05, median baseline −0.003). The synthetic features carry
  ~no salary signal — predictions are effectively a shrunk mean. Documented in
  `legacy_meta.json` caveats; users must not treat legacy predictions as
  financially meaningful.

## Target integrity summary

| Model | Period | Currency | Confidence |
|---|---|---|---|
| india-salary | annual | INR | High — explicit `*_inr` columns, plausible range |
| v2-ibm | monthly | dataset currency (USD per IBM docs) | Medium — documented by source, not INR |
| legacy | unspecified | unspecified | Low — synthetic demo; flagged honestly |

No mixed periods or currencies were found within any single dataset.
