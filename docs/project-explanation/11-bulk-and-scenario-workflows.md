# 11 — Bulk Salary Planning & Scenario Modelling

*Two distinct workflows. Bulk = ML prediction at scale. Scenario = pure arithmetic on stored results.*

## A. Bulk salary planning

### Endpoints (`app/routes/bulk.py`)

1. **Template** — `GET /api/bulk/template` → XLSX with `BULK_TEMPLATE_COLUMNS` + `BULK_TEMPLATE_NOTES` (`bulk.py`).
2. **Validate** — `POST /api/bulk/validate` (multipart) → `_read_upload` → `_check_xlsx_zip`/`_check_df_limits`/`_validate_bulk_df` → `{valid, errors[{row,field,message}], preview}`.
3. **Process** — `POST /api/bulk/process` → `_process_bulk_entries`.
4. **Job lifecycle** — `GET/DELETE /api/bulk/jobs/<token>`, `POST .../scenario`, `GET .../export`.

### Upload parsing (`app/bulk.py`)

- `_read_upload` — detects CSV vs XLSX by content/extension; enforces `MAX_CONTENT_LENGTH=5MB`.
- `_check_xlsx_zip` — **zip-bomb guard**: opens XLSX as zip, sums uncompressed sizes, rejects > `XLSX_MAX_UNCOMPRESSED=64MB` *before* pandas touches it.
- `_check_df_limits` — ≤ `MAX_BULK_ROWS=5000` rows, ≤ `MAX_BULK_COLS=100` cols, ≤ `MAX_CELL_CHARS=2000` per cell.
- `_bulk_row_to_payload` — maps spreadsheet columns → predict payload; `_row_is_blank` skips empties.
- `_validate_bulk_df` — per-row validation reusing `validation._validate_predict_payload`; collects *all* row errors (not fail-fast) so the UI can show a complete error report.

### Processing (`_process_bulk_entries`)

- `ThreadPoolExecutor` with `BULK_SEM` (`threading.Semaphore(BULK_CONCURRENCY=4)`) — bounds concurrent predictions; each worker calls `prediction._predict_row` (or `bulk_india._bulk_india_process` for india kind).
- Results + errors accumulated → `BulkJob` row: `results_json`, `errors_json`, `summary_json` (`_bulk_summary`, `_dept_stats`, `_stats` — department-level aggregates).
- **Job token:** `_new_job_token` (`jobs.py`) — `secrets.token_urlsafe`, only `sha256(token)` stored in `token_hash`; returned once. Acts as capability — anonymous users can process bulk without an account.
- **TTL:** `expires_at = now + BULK_JOB_TTL_MINUTES` (30 min default); `_get_temp_job` rejects expired/missing → 404/410.

### Retrieval, scenario, export

- `GET /api/bulk/jobs/<token>` → full job detail (results, errors, summary, scenario, expiry).
- `GET .../export?format=xlsx|csv` → `export._export_xlsx`/`_export_csv` with `_safe_cell` formula-injection escaping.
- `DELETE` → removes job row.

## B. Increment / scenario modelling (`app/scenario.py::_scenario_calc`)

**Pure `Decimal` arithmetic — explicitly NOT ML** (docstring: "HR increment scenario — arithmetic, NOT an ML prediction").

### Inputs (`POST /api/bulk/jobs/<token>/scenario`)

```json
{
  "increment_pct": 10,                  // global raise %
  "dept_increments": {"Engineering": 12}, // optional per-dept overrides
  "budget": 5000000,                    // optional annual budget cap
  "cap": 200000,                        // optional per-employee salary cap
  "period": "monthly"                   // or "annual"
}
```

### Actual formulas (verified `scenario.py:20-52`)

```
pct        = validate_percent(increment_pct)          # bounded MIN..MAX_INCREMENT_PCT
dept_pct   = {dept: validate_percent(v)}              # ≤100 entries
for each ok row with Current_Salary:
    cur       = to_decimal(Current_Salary)
    p         = dept_pct.get(Department, pct)         # dept override > global
    revised   = cur * (1 + p/100)                     # Decimal arithmetic
    revised   = max(revised, 0)                       # floor at 0
    revised   = min(revised, cap)  if cap             # per-employee cap
    diff      = revised - cur
    cur_native += cur ; proj_native += revised        # payroll totals (native period)
    dept_totals[Department] += {current, projected, employees}
# monthly + annual payroll equivalents via to_monthly/to_annual
# budget check: annual_cost > budget → budget_exceeded = true
```

### Output

```json
{
  "current_payroll": ..., "projected_payroll": ...,
  "payroll_period": "monthly",
  "current_monthly_payroll": ..., "projected_monthly_payroll": ...,
  "current_annual_payroll": ..., "projected_annual_payroll": ...,
  "avg_increment_pct": 10.0,
  "budget": ..., "budget_exceeded": false, "cap": ...,
  "departments": {"Engineering": {"current":..., "projected":..., "employees":n}},
  "per_employee": [{...revised salaries...}],
  "salary_unit": "..."
}
```

Stored back into `BulkJob.scenario_json`; rendered in UI scenario panel (`app.js renderScenario`) and included in exports.

## Security properties (verified)

- Capability-token auth — no session needed, token is unguessable + hashed at rest.
- All arithmetic in `Decimal` — no float drift in payroll totals.
- `validate_percent` bounds increments; `to_decimal` bounds salaries (`MAX_SALARY`).
- Dept-increment dict capped at 100 entries; keys truncated to 100 chars.
- Scenario only operates on rows with `Status=="ok"` and non-null `Current_Salary`.
