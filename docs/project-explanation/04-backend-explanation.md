# 04 — Backend Explanation

## Application factory & composition root

`app/main.py` (233 lines) — `create_app(testing=False)`:

1. `Flask(__name__, template_folder=BASE_DIR/"templates", static_folder=BASE_DIR/"static")`
2. `_validate_config()` — fail-fast production checks (`app/config.py:131`)
3. `app.secret_key` — `ESPS_SECRET_KEY` or random per-process (dev warning)
4. `app.config.update(...)` — `SQLALCHEMY_DATABASE_URI`, `MAX_CONTENT_LENGTH=5MB`, `TESTING`, `SESSION_COOKIE_SECURE`
5. `ProxyFix` only if `ESPS_TRUSTED_PROXY` set; CORS via `flask_cors`
6. `db.init_app(app)`
7. **Seven middleware/`before_request` handlers** registered on `app` (security headers, CORS preflight, rate limiting, CSRF enforcement, audit context, etc. — see `app/main.py` `create_app` body)
8. `schema._ensure_schema()` — Alembic upgrade or legacy migration + admin seed
9. `register_blueprints(app)` — `app/routes/__init__.py` registers `public`, `auth`, `bulk`
10. `app = create_app()` at module level (`main.py:233`) — the WSGI instance

## Route blueprints

| Blueprint | File | Prefix | Routes |
|---|---|---|---|
| `public` | `app/routes/public.py` | none | `/`, `/api/predict`, `/api/bulk_predict`, `/api/model`, `/api/analytics/summary`, `/api/health`, `/api/ready` (+ `_predict_india` helper) |
| `auth` | `app/routes/auth.py` | none | `/api/auth/{login,logout,me,switch-org,change-password}`, `/api/org/members*` (GET/POST/PATCH/DELETE), `/api/admin/{users,organizations}*`, `/api/admin/metrics`, `/api/audit` |
| `bulk` | `app/routes/bulk.py` | none | `/api/bulk/{template,validate,process}`, `/api/bulk/jobs/<token>` GET/DELETE, `.../scenario` POST, `.../export` GET |

Endpoint names are namespaced (`public.predict`, `auth.login`, `bulk.bulk_process`) — no `url_for` usage exists, verified.

## Service modules (Phase 2)

| Module | Key functions | Role |
|---|---|---|
| `app/prediction.py` | `_encode_row`, `_predict_row`, `_india_active`, `_shap_explanation` | Per-row inference dispatch (standard vs india) |
| `app/bulk.py` | `BULK_SEM`, `_check_xlsx_zip`, `_check_df_limits`, `_read_upload`, `_bulk_row_to_payload`, `_validate_bulk_df`, `_stats`, `_process_bulk_entries`, `_bulk_summary`, `_dept_stats` | General bulk pipeline |
| `app/bulk_india.py` | `_bulk_india_rows/validate/process` | India-model bulk variant |
| `app/scenario.py` | `_scenario_calc` | HR raise arithmetic (Decimal, not ML) |
| `app/export.py` | `_safe_cell`, `_export_headers`, `_export_xlsx`, `_export_csv` | Spreadsheet export |
| `app/jobs.py` | `_new_job_token`, `_get_temp_job` | Ephemeral capability-token jobs |
| `app/maintenance.py` | `_METRICS`, `_metric_inc`, `_bounded_delete`, `run_cleanup`, `_sweep_expired_jobs`, `_maybe_sweep_jobs` | Metrics + retention cleanup |

## Leaf modules (Phase 1)

| Module | Contents |
|---|---|
| `app/config.py` | `BASE_DIR`, `MODELS_PATH`, dotenv, `_JsonFormatter`, `_configure_logging`, all constants, `_validate_config` |
| `app/errors.py` | `_json_error` — uniform JSON error responses |
| `app/registry.py` | `models{}`, `active_version`, `active_meta`, `load_registry`, `active_models_dir`, `load_all`, `_verify_model_manifest`, `JOB_FAMILIES`, `ALL_APP_FIELDS` |
| `app/ratelimit.py` | `rate_allow/peek/reset_prefix`, `_client_ip`, `_rate_limited`, `_rate_subject`, `_rate_window_end` — DB-backed fixed-window counters (`rate_limits` table) |
| `app/security.py` | `audit`, `load_session`/`_resolve_session`, `login_required`, `has_role`, `role_required`, `org_query`, `get_org_resource`, `require_csrf`, `_token_hash` |
| `app/schema.py` | `_ensure_schema`, `_alembic_config/upgrade/stamp`, `_migrate_schema`, `_ensure_model_columns`, `_migrate_legacy_users`, `_default_org`, `_seed_admin`, `COLUMN_RENAMES`, `BASELINE_REVISION` |
| `app/validation.py` | `_err`, `_as_int`, `_as_float`, `_as_choice`, `_validate_predict_payload` |

## Middleware & cross-cutting

Registered in `create_app` (order preserved from monolith):
- **Security headers** — CSP, `X-Content-Type-Options`, `X-Frame-Options`, etc.
- **CORS** — `flask_cors` with `ESPS_ALLOWED_ORIGINS`.
- **Rate limiting** — per-route limits via `_rate_limited`/`rate_allow`; constants `API_RATE_LIMIT=300`, `PREDICT_RATE_LIMIT=60`, `BULK_RATE_LIMIT=20`, `SIM_RATE_LIMIT=120`, `ANALYTICS_RATE_LIMIT=30` (per minute, `app/config.py:91-95`).
- **CSRF** — `require_csrf` on mutating authed endpoints; token bound to session row.
- **Audit** — `security.audit()` writes `audit_events` for auth/admin actions.
- **ProxyFix** — only behind `ESPS_TRUSTED_PROXY`.

## Error handling

`_json_error(status, code, message)` returns `{"error": {"code","message"}}` JSON. Validation failures → 422; auth → 401/403; rate limit → 429; model unavailable → 503.

## Background work

No Celery/threads-as-services: bulk processing uses `ThreadPoolExecutor` bounded by `BULK_CONCURRENCY=4` (`ESPS_BULK_CONCURRENCY`) inside the request; cleanup runs opportunistically via `_maybe_sweep_jobs`/`run_cleanup` (CLI: `python -m app sweep`).
