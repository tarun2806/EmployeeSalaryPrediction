# IP-02 — Project Deep-Dive (technical walkthrough)

*For "walk me through your project" and architecture deep-dives. All claims source-verified.*

## Request lifecycle (single prediction)

1. `static/app.js` predict tab → `api("/api/predict", {method:"POST", body})`.
2. `routes/public.py:predict` → `_rate_limited(PREDICT_RATE_LIMIT=60)` → `_validate_predict_payload` → 422 on bad input.
3. `prediction._predict_row(clean)`:
   - `registry.load_all()` lazy-loads active version once.
   - `india` kind → `india_infer.predict_salary(...)`; else `_encode_row` → `le_*.transform` → `attr_model.predict_proba` + `sal_model.predict` + `shap.TreeExplainer`.
4. Response JSON → UI renders salary, risk, explanation, or p10/p90 range.

## Model registry & versioning

- `models/registry.json`: `{active:"v2-ibm", versions:{legacy,v2-ibm,india-salary}}`.
- `ESPS_MODEL_VERSION` env overrides `active` at runtime — instant rollback/A-B without redeploy.
- `load_all()` caches in `models{}` + `active_version`/`active_meta` (module-level mutable state, read at call time).
- `_verify_model_manifest()` runs **before** any `joblib.load`: SHA256SUMS per-file + optional Ed25519 on the manifest itself.

## Bulk pipeline

Upload → `_read_upload` (CSV/XLSX sniff) → `_check_xlsx_zip` (64MB uncompressed cap) → `_check_df_limits` (5k rows/100 cols/2k chars) → `_validate_bulk_df` (per-row, collect all errors) → `_process_bulk_entries` (`ThreadPoolExecutor`, `BULK_CONCURRENCY=4` semaphore) → per-row `_predict_row` → `BulkJob` row + `token_hash` → poll `GET /api/bulk/jobs/<token>` → export xlsx/csv.

## Scenario modelling

`scenario._scenario_calc(results, cfg)` — `Decimal` arithmetic: `revised = cur*(1+pct/100)`, dept overrides, cap, budget check, monthly+annual payroll totals. Stored in `scenario_json`, rendered + exported.

## Auth & multi-tenancy

Login → werkzeug hash verify → `Session` row (`token_hash`=sha256, `csrf_token`, `expires_at`) → cookie. `login_required`/`role_required`/`org_query`/`get_org_resource` enforce authN+Z+tenant isolation. Mutations need `X-CSRF-Token`. Audit events on auth/admin actions.

## DB & migrations

SQLAlchemy + Alembic. `env.py` imports `app.db_models` only. Head `0003_window_end`. `_ensure_schema` handles legacy DBs (stamp+upgrade+backfill). SQLite dev / Postgres prod via `ESPS_DATABASE_URL`. `/tmp` ephemeral on Vercel.

## ML specifics

- Standard: GradientBoostingClassifier (attrition) + GradientBoostingRegressor (salary), StandardScaler + LabelEncoder, SHAP explanations.
- India: 3 quantile regressors (q10/q50/q90) + conformal calibration → honest intervals; title canonicalization via taxonomy.
- Evidence: `ml_results/*.json` asserted by tests.

## Testing pyramid

232 pytest (unit+integration+security) → 20 Playwright E2E → 11 isolation → 14 PG-compat → artifact/bandit/pip-audit/secret-scan CI.

## Deployment

Vercel serverless (`wsgi.py`, CPython 3.12, `/tmp` SQLite) for demo; Gunicorn+Postgres documented for prod.

## If they ask "what would you do differently"

- Persistent DB on the demo (one env var).
- Self-host CDN deps.
- Coverage gate + perf regression in CI.
- Wire the dead `history` table or drop it.
