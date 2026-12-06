# Bulk Workflow UX

## Flow (5 steps, unchanged architecture)

Upload → Validate → Results → Scenario → Export. Stepper is now a semantic
`<ol>`; per-step panels toggle as before.

## Upload (step 1)

- Template card: CSV + Excel downloads, model version, and a column guide now
  rendered from `/api/model.template_columns` — each column shows name,
  required marker (`*`), and description; `bulk_limits` shows formats, 5 MB
  cap, 5,000-row cap.
- Dropzone: click, drag-drop, **and keyboard** (role=button, Enter/Space).
  Client-side rejects non-csv/xlsx and >5 MB with inline `#bulkError` —
  previously `alert()`.
- `#bulkFileName` (aria-live) confirms the selected file.

## Validate (step 2)

- Stat cards: total / valid / invalid / file. Errors table (first 50): row,
  EmpID, employee name, safe message — no stack traces, no internals.
- Sample valid rows table for confidence before processing.
- "Process salary estimates →" disabled when 0 valid rows; "← Re-upload"
  clears the error region.

## Results (step 3)

- Job label shows a truncated session token (never the full token in the UI
  beyond what's needed; full token lives only in memory + export hrefs).
- Search + department filter, sortable headers (now keyboard accessible with
  `aria-sort`), paginated 25/page, skipped-rows card, per-status badges.
- Column headers carry the salary unit/period returned by the API.

## Scenario (step 4)

- HR-arithmetic disclaimer retained: "not an ML prediction of deserved raises".
- Inputs: increment %, optional annual budget cap, optional salary cap
  (native period, labelled), optional department-override JSON (invalid JSON →
  inline error).
- **Period toggle (new)**: Native period / Monthly / Annual segmented control.
  Display-only — every number shown is a field the scenario API itself returns
  (`current_payroll`, `*_monthly_payroll`, `*_annual_payroll`, dept
  `current/projected/*_monthly/*_annual`, row `Period/Monthly/Annual_Diff`).
  Verified value-for-value against the API response in E2E.
- Cards: current payroll, projected payroll, additional annual cost, avg
  increment — labels update with the selected view. Budget-exceeded warning
  banner retained.
- Revised-salaries table (first 200 rows) labels Current/Revised with the
  native period and the delta column with the active view.

## Export (step 5)

- XLSX/CSV links embed the capability token (required by design); token is
  held in memory only — never in localStorage, cookies, or history records.
- Processing failure does NOT auto-resubmit (avoids duplicate jobs after
  uncertain network failures); error is inline with retry by re-click.

## Job lifecycle handling

- 404 (expired/deleted token) → "not found — may have expired or been deleted".
- 503 busy → retry-later message. Network failure → connection message.
- Uploads are never persisted server-side beyond the ephemeral job TTL
  (documented on the history page).
