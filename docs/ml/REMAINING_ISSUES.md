# Phase 3 Remaining Issues

## Must fix before Phase 4

- None blocking. The deployed India model's honest expected performance is
  now documented (temporal MAE ~₹471k, R² ~0.56); users see calibrated
  intervals and honest metadata.

## Phase 4 (infrastructure — carried forward)

- SQLite growth + persistent database; scheduled bulk-job/rate-limit cleanup.
- `datetime.utcnow()` migration (deprecation warnings in test output).
- Production request wall-clock timeouts; Cloudflare config; Vercel
  ephemeral `/tmp` storage for jobs/DB.
- Manual browser IndexedDB isolation test (Phase 1 carry-forward).

## Phase 5 / 6 (product)

- Native-period scenario toggle (Phase 2 carry-forward).
- Optional: retrain India quantile models on the temporal split end-to-end
  (train on earliest 80%, validate on latest 20%) so deployed artifacts
  match the honest evaluation protocol — requires explicit approval since it
  changes production model files.
- Drift monitoring: no live monitoring exists. Recommended future work —
  log prediction-input feature distributions (city/industry/title mix,
  posted_year), compare against `preprocess.json` fingerprints periodically,
  alert on coverage/MAE proxy drift. Documented only; not implemented.

## Production / model limitations (accepted, documented)

- **Legacy model is non-predictive**: synthetic features carry ~no salary
  signal (holdout R² ≤ 0). Retained for API compatibility; metadata says so.
- **Salary target is posted-midpoint, not offer/earnings** — sampling bias
  inherent to the source.
- **Currency honesty**: India = INR annual (high confidence); IBM = dataset
  currency monthly (USD per source docs, NOT INR); legacy = unspecified.
- **Conformal constant approximation**: `d=₹308,970` derived from models
  trained on 70% of train; deployed models trained on 100%.
- **Subgroup undercoverage**: conformal intervals undercover for tiny
  seniority tails (director n=52 → 36.5%; 11-15 yrs n=59 → 33.9%) —
  marginal guarantees, not conditional.
- **Regression to mean**: >₹15L salaries underpredicted 76.8% of the time;
  <₹4L overpredicted 72.7%. Systematic, documented.
- **`posted_year` extrapolation**: inference uses current year (2026+),
  beyond most training years — mild extrapolation.
- **Manifest unsigned**: SHA256SUMS detects corruption/tampering only if the
  manifest itself isn't rewritten. Pin the manifest hash in deployment
  config for production.
- **Duplicate-feature rows in IBM data** (55) and absent employee IDs —
  group leakage cannot be fully excluded.
- **MAPE instability**: near-zero targets guarded (`max(y,1)`); MAPE reported
  but never used for model selection.
