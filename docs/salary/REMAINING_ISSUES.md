# Phase 2 Remaining Issues

## Must fix before Phase 3

None blocking. Salary units are explicit end-to-end; scenario math is
period-correct and Decimal-based; bulk reconciliation holds.

## Phase 3 (ML methodology — explicitly out of scope here)

- Model output calibration/range quality (India p10–p90 coverage is
  recorded in `interval_validation.json`; standard model has no interval).
- `monthly_income_dataset_currency` is an unspecified dataset currency —
  UI labels it "USD/month (dataset)" as a display convention, not a
  verified fact. If the IBM dataset currency is confirmed non-USD, update
  `salary_utils.currency_symbol` / frontend labels.
- Whether `Current_Monthly_Salary`/`Salary` columns in standard-model
  uploads should additionally accept an explicit `Salary_Unit` column —
  currently the column name alone declares monthly; a future enhancement,
  not a defect.

## Phase 4 (platform/data architecture)

- `datetime.utcnow()` deprecation warnings throughout `app/main.py` — cosmetic
  now; migrate to timezone-aware datetimes with the DB work.
- SQLite single-writer + table growth (`rate_limits`, `audit_events`,
  `bulk_jobs`); needs scheduled cleanup + possibly Postgres for
  multi-instance deploys.
- `_maybe_sweep_jobs` is opportunistic (needs API traffic); a real
  scheduler/cron remains a Phase 4 operational task.
- `BulkJob.results_json` stores full per-row results until TTL — fine at
  current scale; revisit retention if bulk volume grows.

## Phase 5 (frontend/UX)

- Scenario UI shows monthly-equivalent payroll cards plus a period note;
  a future iteration could toggle native-period display.
- `fmt()`/`fmtSalary` display helpers are presentational only — backend
  remains source of truth (verified: no second calculation engine in JS).

## Phase 6 / production deployment

- Fixed-window rate limiter allows a boundary burst of up to 2× limit —
  documented trade-off; a sliding-window or edge (Cloudflare) limit is
  the production answer.
- Vercel `/tmp` SQLite is ephemeral — admin/audit/rate-limit state needs
  persistent storage before real production use.
- No per-request wall-clock timeout in Flask — rely on proxy/gunicorn
  `timeout` in production.
- Regenerate `models/SHA256SUMS` after any retrain (Phase 3 concern).

## Test-suite note

`test_predict_rate_limited_per_ip` / `test_bulk_rate_limited` were flaky
(fixed-window boundary straddle, ~13% failure chance). Fixed by pinning
`time.time` in those tests — behavior asserted is unchanged.
