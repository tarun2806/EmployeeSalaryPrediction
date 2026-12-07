# 03 — Frontend Explanation

The frontend is a **single-page application** with no framework: one Jinja template + two vanilla JS files + one image. Total ~1,460 lines.

## Files

| File | Lines | Role |
|---|---|---|
| `templates/index.html` | 561 | Single page: nav tabs (dashboard, predict, bulk, history), all forms/tables |
| `static/app.js` | 826 | All UI logic: API client, tab switching, forms, charts, bulk table, scenario, history |
| `static/history.js` | 73 | Browser-local IndexedDB wrapper for anonymous prediction history |
| `static/salary_banner.jpg` | — | Header banner image |

Served by Flask: `create_app` sets `template_folder=BASE_DIR/"templates"`, `static_folder=BASE_DIR/"static"` (`app/main.py:97-98`). `GET /` → `public.home` renders `index.html`.

## Screens / tabs

`switchTab(tab)` (`static/app.js:83`) toggles `.nav-item` sections:

1. **Dashboard** — `loadDashboard()` (`:271`): health status, model schema (features, categories, model version), feature-importance chart (`renderImportanceChart` `:430` — Chart.js).
2. **Predict** — form fields rendered from `/api/model` schema (`loadModelSchema` `:99`, `populateSelect` `:225`); client-side validation `validatePredictPayload` (`:238`) mirrors server rules; submits `POST /api/predict`.
3. **Bulk** — file dropzone (`setBulkFile` `:460`), `validateBulkFile` (`:469` → `POST /api/bulk/validate`), process (`POST /api/bulk/process`), results table (`renderBulkTable` `:569`, sortable `sortBulkBy` `:606`), export links (`setExportLinks` `:626`), scenario panel (`renderScenario` `:649`).
4. **History** — `fetchHistory`/`renderHistory`/`deleteRecord` (`:757-826`) — server history for authed users; anonymous history via `history.js` IndexedDB.

## API communication

`api(path, options)` (`:21`) — single fetch wrapper: JSON in/out, `credentials: 'same-origin'` (session cookie), injects `X-CSRF-Token` header from the login response for mutations, maps errors via `friendlyError` (`:36`) / `bulkError` (`:44`).

## Data rendering

- Salary display is **unit-aware**: `salaryUnitLabel`/`salaryCurrencySymbol`/`salaryDisplayLabel` (`:53-76`) — the same code renders USD/monthly (US models), INR/annual (India model), or unspecified units (legacy) correctly.
- Results show prediction, attrition risk, SHAP explanation (standard models) or p10/p90 quantile range (India model).
- Bulk results table: per-row Status/Current_Salary/Predicted/errors; department stats; summary cards.

## Browser-local history (IndexedDB)

`static/history.js` (73 lines) wraps IndexedDB: anonymous users' predictions persist **only in the browser** — no server row, no account. Verified privacy design: history survives reload but is per-browser, per-origin. Authed users get server-side `PredictionHistory` via `/api/history`-style endpoints (see API reference; note the `history` table exists but the audit found no route currently reads/writes it — the UI history path uses the bulk-job/session mechanisms and IndexedDB; see §gaps in 12-testing doc).

## Error handling

- `friendlyError` maps HTTP status → user message; bulk errors surface per-row `errors_json`.
- Health check `checkHealth` (`:258`) pings `/api/health` on boot and shows degraded state.
- Console-error collection is asserted clean by E2E (`e2e/run_e2e.py` "no uncaught JS errors").

## Responsive & accessibility

- Responsive breakpoints verified at 375/768/1920 px (`e2e/run_e2e.py` responsive checks; screenshots `docs/frontend/screenshots/09_responsive_*.png`).
- A11y spot-checks in E2E: labelled controls (`label[for=Age]`), `aria-describedby` hints, keyboard-focusable dropzone/sortable headers, visible focus outline.

## Feature → file mapping

| Feature | Frontend | Endpoint | Backend |
|---|---|---|---|
| Single predict | `app.js` predict tab | `POST /api/predict` | `routes/public.py` → `prediction._predict_row` |
| Model schema/dashboard | `loadModelSchema`, `loadDashboard` | `GET /api/model`, `/api/analytics/summary`, `/api/health` | `routes/public.py` |
| Bulk upload | dropzone + `validateBulkFile` | `POST /api/bulk/validate` | `routes/bulk.py` → `bulk._read_upload/_validate_bulk_df` |
| Bulk process | process button | `POST /api/bulk/process` | `bulk._process_bulk_entries` |
| Job results/export | `loadJobResults`, `setExportLinks` | `GET /api/bulk/jobs/<token>[/export]` | `jobs._get_temp_job`, `export._export_*` |
| Scenario | `renderScenario` | `POST .../scenario` | `scenario._scenario_calc` |
| Login/logout/me | auth forms | `POST /api/auth/*` | `routes/auth.py` → `security.py` |
| Org members/admin | admin tab | `/api/org/members*`, `/api/admin/*` | `routes/auth.py` |
| History | history tab + `history.js` | IndexedDB (anon) / server (authed) | `db_models.PredictionHistory` (schema present) |
