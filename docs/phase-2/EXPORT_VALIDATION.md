# Export Validation

Both exporters read the **same stored job results** the UI displays —
exports cannot diverge from application values because there is only one
result set.

## CSV (`_export_csv`)

- UTF-8 `text/csv`, `Content-Disposition: attachment`.
- Header row from `_export_headers()`: `EmpID, Employee, Department,
  Job_Title, Current_Salary, Estimated_Salary, Salary_Delta,
  [Salary_Unit, Salary_Period], [Salary_P10, Salary_P90], Risk, Status`.
- Unit columns appear when results carry unit metadata (always, for jobs
  created after Phase 2).
- Optional `SCENARIO` block: `salary_period=…`, `salary_unit=…`, then
  `current_payroll`, `projected_payroll`, `current_annual_payroll`,
  `projected_annual_payroll`, `current_monthly_payroll`,
  `projected_monthly_payroll`, `total_additional_annual_cost`,
  `avg_increment_pct`, `budget_exceeded` — labels reflect the job's real
  period, not a hardcoded "monthly".
- Optional `VALIDATION ERRORS` block with Row/EmpID/Employee/Error.

## XLSX (`_export_xlsx`)

- Sheets: `Salary Results` (same headers/values as CSV),
  `Department Summary` (per-dept n, avg/median/min/max of estimated and
  current salaries — same `_stats`-consistent aggregates as the API),
  `Increment Scenario` (when a scenario was computed; `Unit/Note` column
  labels each metric `per-monthly`/`per-annual`/`annual`/`percent`/
  `boolean`; department impact uses native-period values with
  period-correct column names), `Validation Errors`.
- Numeric cells written as numbers (openpyxl), not pre-formatted strings.

## Formula-injection protection

`_safe_cell()` prefixes any string starting with `=`, `+`, `-`, `@` with
`'` in **both** exporters, applied to every text cell (headers included).
Verified by `test_bulkplan.py::test_export_csv_and_xlsx` (name
`=cmd|'/c calc'!A1`) and `test_salary_correctness.py` (`=HYPERLINK(x)`).

## Round-trip verification (tests)

- `test_bulk_export_csv_and_xlsx_consistency`: exported
  `Estimated_Salary` equals the job-detail API value; `Salary_Period`
  column reads `monthly`; `Salary_Unit` header present.
- `test_bulk_export_scenario_sheet_labels`: CSV scenario block contains
  `salary_period=monthly` and annual payroll keys.
- India exports carry `Salary_Period: annual` and annual payroll labels —
  verified via `test_india_scenario_uses_annual_period` + export path.

## Known limits

- XLSX "Department Summary" uses float `round(…,2)` (display sheet);
  authoritative stats remain the API `_stats`/`_dept_stats` values.
- CSV has no typed cells; consumers must parse numbers themselves.
