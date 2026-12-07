# IP-06 — API & Backend Questions (Q&A)

## Design

**Q: How many API endpoints and how organized?**
29 routes + static, grouped into 3 blueprints: `public` (predict/model/health), `auth` (login/org/admin/audit), `bulk` (upload/jobs/scenario/export). `app/routes/`.

**Q: How does rate limiting work?**
`ratelimit.py` — DB fixed-window counters in `rate_limits` table (`key`, `window_end`, `count`). `rate_allow`/`rate_peek`/`rate_reset_prefix`; `_client_ip` for per-IP keys; `_rate_subject` for per-user. Limits: API 300, predict 60, bulk 20, scenario 120, analytics 30 per min.

**Q: How does CSRF protection work?**
`require_csrf` on mutating authed endpoints; per-session `csrf_token` (sessions table), sent as `X-CSRF-Token` header, constant-time compare. Anonymous endpoints exempt.

**Q: How are bulk jobs secured without login?**
Capability token: `secrets.token_urlsafe` → returned once; `sha256(token)` stored in `bulk_jobs.token_hash`. Unauthenticated but unguessable; expires in 30 min.

**Q: How are uploads validated?**
`_read_upload` (CSV/XLSX sniff) → `_check_xlsx_zip` (64MB uncompressed zip-bomb guard) → `_check_df_limits` (5MB file, 5k rows, 100 cols, 2k chars/cell) → `_validate_bulk_df` per-row → collect all errors.

**Q: How are exports made safe?**
`export._safe_cell` prefixes formula-leading chars (`=`,`+`,`-`,`@`) → CSV/XLSX injection prevented; `_export_headers` canonical columns; `_export_xlsx`/`_export_csv`.

**Q: How does error handling work?**
`_json_error(status, code, message)` → `{"error":{...}}`; 422 validation, 401/403 auth, 404, 413 too large, 429 rate, 503 model unavailable.

## Specific endpoints

**Q: What does `GET /api/model` return?**
`{active_version, available_versions, kind, features, categories, salary_unit, bulk_limits, ...}` + india `interval_validation.json` data. Powers the predict form schema.

**Q: What does `GET /api/health` vs `/api/ready` return?**
health: `{status,db_ok,models_loaded}` (liveness). ready: `{status,checks:{database,model_artifacts,schema}}` (readiness — all must be true).

**Q: How does `/api/predict` handle the two model kinds?**
`_india_active()` checks `models["_kind"]=="india_salary"` → `india_infer.predict_salary` (title/exp/city → INR annual+p10/p90); else standard `_predict_row` (features → salary+risk+SHAP).

**Q: What is `/api/bulk_predict` vs `/api/bulk/process`?**
`bulk_predict` = synchronous small multi-row predict (no job). `bulk/process` = async job-based pipeline with token, persistence, scenario, export — for real HR uploads.

**Q: How does scenario differ from prediction?**
Scenario (`scenario._scenario_calc`) is `Decimal` arithmetic on stored bulk results — raise %, dept overrides, budget/cap — NOT ML. Clearly labeled in docstring/UI.

**Q: How does admin metrics work?**
`maintenance._metric_inc` counters → `GET /api/admin/metrics` (SUPER_ADMIN) → `_METRICS` dict.

## Middleware order

**Q: What's the middleware/`before_request` order?**
Registered in `create_app`: security headers, CORS, ProxyFix, rate-limit, CSRF, audit — order preserved from monolith (verified Phase 3).

**Q: How does the app handle request size?**
`MAX_CONTENT_LENGTH=5MB` → Flask/werkzeug 413 on larger uploads.

**Q: How are jobs cleaned up?**
`_maybe_sweep_jobs`/`_sweep_expired_jobs` throttled opportunistically; `run_cleanup` deletes expired sessions/rate_limits/jobs/audit in `_bounded_delete` batches; CLI `python -m app sweep`.
