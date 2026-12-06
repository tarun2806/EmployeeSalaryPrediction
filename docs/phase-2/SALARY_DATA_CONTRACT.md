# Salary Data Contract

## Canonical internal representation

Every salary value carries an explicit **period**:

| period    | meaning                          | produced by                          |
|-----------|----------------------------------|--------------------------------------|
| `monthly` | one month, dataset currency      | standard models (`legacy`, `v2-ibm`) |
| `annual`  | one year, INR                    | India model (`india-salary`)         |

`salary_utils.period_of_salary_unit()` maps model `salary_unit` metadata
to a period. `inr_annual`/`INR_ANNUAL`/`*annual*`/`*year*` → `annual`;
everything else → `monthly`. There is **no hourly support** — no model
consumes hourly input.

## API surface

- `GET /api/model` → `active_version`, `kind`, `salary_unit`, features.
- `POST /api/predict` → prediction + `model_version`, `salary_unit`,
  `salary_period` (standard); India predict returns `salary_annual_inr`,
  `salary_unit: "inr_annual"`.
- `POST /api/bulk/process` → `summary.salary_unit`, `summary.salary_period`;
  each result row has `Salary_Unit`, `Salary_Period`.
- `GET /api/bulk/jobs/<token>` → top-level `salary_unit`, `salary_period`.
- `POST /api/bulk/jobs/<token>/scenario` → `salary_period`,
  `payroll_period`, native + equivalent payroll keys, `salary_unit`.
- `GET /api/bulk/jobs/<token>/export?format=csv|xlsx` → `Salary_Unit` /
  `Salary_Period` columns; scenario sheet labelled with the real period.

## Bulk input columns

### Standard model (`/api/bulk/validate|process`, `/api/bulk_predict`)

Required: `Department`, `Job_Title`, `Age`, `Experience` (aliases
`Years_Experience`, `Years_At_Company`), `Satisfaction` (alias
`Satisfaction_Level`), `Gender`.
Optional: `Employee_ID`, `Employee_Name`, `Current_Monthly_Salary` (alias
`Salary` — **always interpreted as monthly, dataset currency**), promotion
fields, `Monthly_Hours` (aliases `Average_Monthly_Hours`, `Hours`).

> The standard model was trained on monthly salaries. Uploading annual
> figures under `Current_Monthly_Salary`/`Salary` is a **documented
> misuse** — the column name declares the unit; magnitude is never used to
> guess. There is no auto-detection.

### India model

Columns: `Employee_ID`, `Employee_Name`, `Job_Title` (required, resolved
via `india_infer.resolve_title`), `City`, `Years_Experience`, `Seniority`,
`Industry`, and salary:

- `Current_Annual_Salary` — used as-is (annual INR).
- `Current_Monthly_Salary` or `Salary` — **explicitly monthly INR**,
  converted ×12 to annual. Recorded as `Current_Salary_Unit:
  "inr_monthly_x12"` on the result row.
- If both annual and monthly columns are present, **annual wins**.

## Validation rules (server-authoritative)

| input            | rule                                                        |
|------------------|-------------------------------------------------------------|
| salary           | finite Decimal, 0 ≤ v ≤ 1e9, rejects NaN/±inf/bool/None/str-garbage |
| increment pct    | finite, −100 ≤ p ≤ 1000 (decreases allowed to −100%)        |
| dept pct         | same bounds, ≤100 department entries                        |
| budget, cap      | finite Decimal ≥ 0, ≤1e9                                    |
| experience       | 0–60 years (India), model-range checked (standard)          |
| strings          | ≤200 chars/cell (parser limit), category-checked            |

Errors identify the row number and field; internal exceptions are never
leaked. Frontend validation is UX-only; the backend is authoritative.

## Reconciliation

`total_rows = valid + invalid + blank` for every bulk response
(`reconciles: true`). Blank rows (all cells empty) are counted separately
and documented — they are neither records nor errors.
