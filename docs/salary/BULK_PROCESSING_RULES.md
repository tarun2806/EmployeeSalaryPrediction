# Bulk Processing Rules

## Pipeline

1. `POST /api/bulk/validate` — parse + classify only; returns counts,
   samples, first 100 errors, supported categories.
2. `POST /api/bulk/process` — parse, validate, predict every valid row,
   store in an **ephemeral token-gated job** (`BulkJob`, TTL
   `BULK_JOB_TTL_MINUTES`, default 30). Only `token_hash` (SHA-256) is
   persisted; the raw token is returned once.
3. `GET /api/bulk/jobs/<token>` — results + summary + unit metadata.
4. `POST /api/bulk/jobs/<token>/scenario` — HR increment arithmetic.
5. `GET /api/bulk/jobs/<token>/export?format=csv|xlsx`.
6. `DELETE /api/bulk/jobs/<token>` — early cleanup.

There is no job-listing endpoint; jobs cannot be enumerated. Unknown,
expired, and deleted tokens all return the same 404.

## Row classification & reconciliation

```
total_rows = succeeded(ok) + failed(prediction) + validation_errors + blank_rows
```

- `succeeded`/`failed` come from `_process_bulk_entries` /
  `_bulk_india_process`; `validation_errors` from `_validate_bulk_df` /
  `_bulk_india_rows`; `blank_rows` counts all-empty rows.
- `summary.reconciles` asserts the identity; tests verify it.
- A failed row is **never** silently dropped — it appears in `results`
  with `Status:"failed"` and an `Error`, or in `errors[]` with its row
  number.

## Standard model (`_validate_bulk_df` → `_process_bulk_entries`)

- Duplicate non-empty `Employee_ID` → error.
- Missing required fields → error listing the fields.
- `Current_Monthly_Salary`/`Salary` → `su.to_decimal` (finite, ≥0,
  ≤1e9); invalid → row error. Optional — absent salary is valid.
- Payload re-validated through `_validate_predict_payload` (categories,
  ranges) — bulk uses the **same** validation as single predict, so bulk
  and individual predictions agree.
- Model output finiteness checked per row; failures become `failed` rows.
- Result rows carry `Salary_Unit`/`Salary_Period` from `active_meta`.

## India model (`_bulk_india_rows` → `_bulk_india_process`)

- `Job_Title` resolved via `india_infer.resolve_title`; unsupported →
  territory-level error.
- `Years_Experience` must be finite, 0–60.
- Salary: `Current_Annual_Salary` as-is; else `Current_Monthly_Salary`/
  `Salary` ×12 (explicit monthly→annual). Invalid → row error.
- `City`/`Seniority`/`Industry` length/type checked (≤200 chars).
- Prediction via `india_infer.predict_salary`; `salary_annual_inr`,
  p10/p90, support level, market observations passthrough.
- Results carry `Salary_Unit:"inr_annual"`, `Salary_Period:"annual"`,
  `Current_Salary_Unit` (e.g. `inr_monthly_x12`).

## Concurrency & cleanup

- `BULK_SEM` (bounded semaphore, `BULK_CONCURRENCY=4`) caps concurrent
  bulk jobs → `503 BUSY` rather than unbounded queueing.
- `_sweep_expired_jobs()` runs on job access **and** via
  `_maybe_sweep_jobs()` — a time-throttled sweep (≤1/min) on `/api/*`
  traffic, so abandoned jobs are deleted even if never touched again.
- Upload size ≤5 MB, ≤5000 rows, ≤100 cols, ≤2000 chars/cell; magic-byte
  and zip-bomb checks in `_read_upload`.
- Uploaded spreadsheets are parsed in memory and never written to disk
  or retained; only derived results live in the job row until TTL/delete.
