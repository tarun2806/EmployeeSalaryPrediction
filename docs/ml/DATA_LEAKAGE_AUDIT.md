# Data Leakage Audit

Method: inspected every train/eval path in `ml/india_pipeline.py`,
`ml/train_eval.py`, `train.py`, `ml/datasets.py`, plus inference
(`ml/india_infer.py`, `app/main.py`). Experiments in `ml/phase3_audit.py`.

## Confirmed leakage — fixed

### L1. Temporal leakage via random split (India) — HIGH

- **Evidence**: `evaluate_models` used `train_test_split(test_size=0.2,
  random_state=42)` on data ordered by `posted_month` (2024-01→2026-06).
  Random split places future postings in train and past postings in test —
  the model learns salary levels it "shouldn't" know when predicting earlier
  periods, and vice versa.
- **Measured effect** (`phase3_split_comparison.json`): random split is
  ~10.3–10.7% optimistic on MAE across GBM/HistGB/RF (e.g. GradientBoosting
  MAE 422,342 random vs 471,463 temporal).
- **Root cause**: split ignored the dataset's temporal structure.
- **Fix**: `evaluate_models(split="time")` is now the default — chronological
  holdout, test = latest ~20% by `posted_month` (n_test=2,234 of 11,172).
  `split="random"` retained only for reproducibility comparison.

### L2. Feature-selection leakage: full-data category bucketing — MEDIUM

- **Evidence**: `engineer_features` computed `top_cities`/`top_industries`
  via `value_counts()` on the **entire** clean frame; `evaluate_models`
  then split. Holdout rows influenced which categories survived bucketing.
- **Fix**: `_rebucket_train_only(X, groups, tr_idx)` recomputes top-N lists
  from train rows only inside `evaluate_models`. Deployed artifacts are
  unaffected (they train on 100% of data, so full-data buckets are the
  correct inference contract — persisted in `preprocess.json`).

### L3. Deployed quantile models trained on evaluation holdout — MEDIUM

- **Evidence**: `train_range_models` fits q10/q50/q90 HistGB on 100% of clean
  data; the historical `interval_validation.json` evaluated on a holdout that
  was inside that training set → coverage numbers were optimistic.
- **Status**: documented, not silently retrained (changing deployed artifacts
  requires explicit approval). Honest temporal metrics now recorded in
  `models/india_candidate/meta.json`. Interval calibration (below) was
  measured with proper train/calibration/test separation.

## Checked — no leakage found

- **Target-derived features**: none. Feature list audited; `salary_*` columns
  never enter `FEATURE_COLS`.
- **Preprocessing fit scope (IBM/v2, legacy)**: `LabelEncoder`/`StandardScaler`
  fit on train split only in `ml/train_eval.py` / `train.py`; pipelines
  serialize fitted state; inference reuses artifacts (no refit).
- **Imputation**: `SimpleImputer(strategy="most_frequent")` inside a
  `ColumnTransformer` pipeline fit on train only.
- **Unknown categories at inference**: `OrdinalEncoder(handle_unknown=
  "use_encoded_value", unknown_value=-1)`; India inference maps unseen
  city/industry to `"Other"` via persisted top-N lists.
- **Scaling on test**: no — scalers are pickled artifacts.
- **Duplicate rows across splits**: India cleaning removes exact +
  near-duplicate postings *before* splitting (0 remain); IBM has 55
  duplicate-feature rows but no IDs — residual risk documented.
- **Employee/group leakage**: no employee identifiers exist in any dataset;
  cannot be fully ruled out for IBM — documented limitation.

## Residual risks (documented, not fixed this phase)

- Deployed India point/quantile models still trained on 100% of data —
  future retrain should use the temporal split for an honest final artifact.
- `posted_year` is a feature; at inference it uses the *current* year, which
  extrapolates beyond training years (2024–2026) — acceptable but noted.
