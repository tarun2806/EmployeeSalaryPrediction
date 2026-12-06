# Phase 2 Audit — Salary Calculation Correctness

Scope: every salary-related path in the local repository — single predict,
bulk CSV/XLSX processing (standard + India models), scenario arithmetic,
CSV/XLSX export, department statistics, and frontend display labels.

## Canonical representation

`salary_utils.py` (new module) is the single source of truth:

- **Period** is explicit everywhere: `"monthly"` (standard model,
  `inr_monthly` or `monthly_income_dataset_currency`) or `"annual"`
  (India model, `inr_annual`). No hourly support exists — no model consumes
  hourly input, so none was invented.
- **Money math** uses `decimal.Decimal` internally; floats appear only at
  JSON/ML boundaries.
- **Rounding** happens once, at output, via `money_out()` → 2 dp,
  `ROUND_HALF_UP`. Intermediate values are never rounded.
- **Units are never inferred from magnitude.** A column name, model
  metadata, or API field declares the period.

## Issues found and fixed

| ID | Severity | Location | Problem | Fix |
|----|----------|----------|---------|-----|
| P2-01 | High | `_scenario_calc` | Payroll/deltas computed in whatever unit the caller assumed; annual (India) salaries would have been labelled "monthly" and divided inconsistently | Rewrote scenario to be period-aware: native-period payroll plus monthly/annual *equivalents*; cap applies in native period; budget compares annual cost |
| P2-02 | High | `_bulk_india_rows` | `Current_Monthly_Salary`/`Salary` columns were previously not converted — monthly values would have been compared against annual estimates | Monthly columns are now explicitly ×12 to annual INR; source unit recorded per row (`Current_Salary_Unit`) |
| P2-03 | High | `_validate_bulk_df` / `_process_bulk_entries` | Salary parsing accepted raw floats; NaN/negative/oversized values could reach results | All salary inputs go through `su.to_decimal` (finite, ≥0, ≤1e9) |
| P2-04 | Medium | `_bulk_summary`, `_dept_stats`, job detail | Summaries lacked unit metadata; stats could silently mix periods | `salary_unit`/`salary_period` added to summary, dept stats context, and `/api/bulk/jobs/<token>` response |
| P2-05 | Medium | `_export_csv`, `_export_xlsx` | Exports had no unit column; scenario sheet labels assumed monthly | `Salary_Unit`/`Salary_Period` columns added; scenario sheet labels use the job's actual period |
| P2-06 | Medium | `predict`, `_predict_india`, bulk row loop | Model outputs were not checked for NaN/negative before serialization | Finite/non-negative guards on all prediction outputs (500 `PREDICTION_ERROR` instead of leaking NaN) |
| P2-07 | Medium | `_validate_bulk_df`, `_bulk_india_rows` | Blank rows were silently dropped with no reconciliation | Blank rows counted separately; `total = valid + invalid + blank` verified (`reconciles` flag) |
| P2-08 | Low | `bulk_predict` (legacy), `index.html`, `script.js` | Legacy response lacked unit metadata; UI labels hardcoded "monthly" | Unit metadata added; bulk table headers and scenario note are unit-aware |
| P2-09 | Low | job cleanup | Expired jobs were only swept on access to *that* job | Bounded time-based sweep (`_maybe_sweep_jobs`, ≤1/min) runs on API traffic |

## Verified correct (no change needed)

- `_read_upload` magic bytes, zip-bomb guard, row/column/cell limits.
- `_safe_cell` formula-injection escaping in both exporters.
- Token-gated job isolation (`token_hash` only persisted; uniform 404).
- `_stats` mean/median/min/max with empty/single/identical handling.
- Rate limiter atomicity (DB-backed fixed window); `Retry-After` on 429.
- India `resolve_title` taxonomy and interval metadata passthrough.

## Test evidence

See `PHASE_2_TEST_REPORT.md`. New suite: `tests/test_salary_correctness.py`
(58 tests). Full suite result recorded after final run.
