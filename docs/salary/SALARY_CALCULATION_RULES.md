# Salary Calculation Rules

All money math: `decimal.Decimal` internally → `money_out()` once at the
JSON/export boundary (2 dp, ROUND_HALF_UP). Floats exist only at ML/JSON
edges. Source: `salary_utils.py`, `_scenario_calc` in `app/main.py`.

## Conversions

```
to_annual(v, "monthly")  = v * 12
to_annual(v, "annual")   = v
to_monthly(v, "annual")  = v / 12        (exact Decimal division)
to_monthly(v, "monthly")= v
```

Unknown periods raise `SalaryValidationError`. Conversions are applied
exactly once per value; results carry both native and equivalent figures.

## Scenario arithmetic (`_scenario_calc`)

Pure function — stored results are never mutated; re-running never
compounds.

For each ok-row with `Current_Salary`:

```
p          = dept_increments.get(Department, increment_pct)   # percent
revised    = current * (1 + p/100)
revised    = max(revised, 0)            # defensive; p ≥ -100 already ensures
revised    = min(revised, cap)          # cap is in the NATIVE period
Period_Diff   = revised - current       # native period
Monthly_Diff   = (revised - current) converted to monthly
Annual_Diff    = Monthly_Diff * 12
```

Totals:

- `current_payroll` / `projected_payroll` — **native period** (labelled by
  `payroll_period`).
- `current_monthly_payroll` / `projected_monthly_payroll` — monthly
  equivalents (legacy key names, truthful for both periods).
- `current_annual_payroll` / `projected_annual_payroll` — annual
  equivalents.
- `total_additional_annual_cost = projected_annual - current_annual`.
- `budget_exceeded = total_additional_annual_cost > budget` — budget is an
  **annual-cost** cap, matching the UI label "Budget cap (annual cost)".
- `cap` applies per-employee to `revised` in the native period.

Validation: `increment_pct` ∈ [−100, 1000]; department overrides same
bounds, ≤100 entries; NaN/Infinity/bool/None rejected; negative results
impossible (floor 0). Failed rows and rows without `Current_Salary` are
skipped, not zeroed.

## Statistics (`_stats`, `_dept_stats`, `_bulk_summary`)

- mean/median/min/max over finite numerics only; `n` reported.
- Empty input → all `None`, `n=0` — never a misleading 0.
- Department stats group only `Status=="ok"` rows; current-salary stats
  use only rows that have a salary (`employees_with_salary` reported).
- All values within one job share one `salary_unit`/`salary_period` —
  stats never mix monthly and annual.

## Prediction outputs

- Standard model: `Estimated_Salary` in model's native period
  (`inr_monthly` or dataset-monthly), rounded 2 dp.
- India model: `salary_annual_inr` + `salary_p10_inr`/`salary_p90_inr`
  (annual INR), interval is a conformal range — **not** a confidence
  interval (per model's own `range_note`).
- Every prediction output is checked `isfinite` and `>= 0` before
  serialization; violations → `500 PREDICTION_ERROR`, never NaN in JSON.

## Bulk row pipeline

`CSV/XLSX → _read_upload (signature/limits) → _validate_bulk_df|
_bulk_india_rows → _process_bulk_entries|_bulk_india_process → results
+ summary → ephemeral token-gated job → exports/scenario`

Row classification: `ok` (prediction succeeded) | `failed` (prediction
error — row preserved with `Error`) | validation `errors[]` (rejected
before prediction) | `blank_rows` (empty, ignored). Counts reconcile:
`total = ok + failed + errors + blank`.
