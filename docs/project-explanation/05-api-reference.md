# 05 — Complete API Reference

All 29 routes + static, verified against `app.url_map` at commit `dcce3af`. Source column cites the blueprint file. AuthN = session cookie; AuthZ = role/org scope.

Rate limits (per minute, `app/config.py`): predict 60, bulk 20, scenario 120, analytics 30, general API 300.

---

## Public blueprint — `app/routes/public.py`

### `GET /` — `public.home`
- **Auth:** none. **Response:** renders `templates/index.html` (HTML).

### `POST /api/predict` — `public.predict`
- **Auth:** none (anonymous allowed). Rate: 60/min.
- **Request (standard model v2-ibm/legacy):** JSON `{Age, Gender, Department, Job_Title, Experience, Satisfaction, Promotion, ...}` — fields per `registry.active_feature_fields()`; India model: `{Job_Title, Experience, City, Industry?, ...}` dispatched by `_india_active()`.
- **Validation:** `_validate_predict_payload` → 422 on bad/missing/unknown fields.
- **Response 200:** `{salary, salary_unit, period, risk_score, explanation (SHAP top features), model_version, ...}` (standard) or `{salary_annual_inr, salary_p10_inr, salary_p90_inr, canonical_title, job_family, city_bucket, ...}` (india).
- **Errors:** 422 validation, 429 rate limit, 503 model unavailable.

### `POST /api/bulk_predict` — `public.bulk_predict`
- **Auth:** none. Synchronous multi-row predict (small batches).
- **Request:** `{rows: [...]}` or payload list. **Response:** per-row results array.
- **Errors:** 422, 429, 503.

### `GET /api/model` — `public.model_info`
- **Auth:** none. Rate: analytics-class.
- **Response:** `{active_version, available_versions, kind, features, categories{Gender,Department,Job_Title or City...}, salary_unit, bulk_limits{formats,max_file_mb:5,max_rows:5000}, ...}` plus `interval_validation.json` data for india kind.

### `GET /api/analytics/summary` — `public.analytics_summary`
- **Auth:** none. Rate: 30/min. **Response:** aggregate stats for dashboard charts.

### `GET /api/health` — `public.health`
- **Auth:** none. **Response:** `{status:"ok", db_ok:bool, models_loaded:bool}` — verified live: `{"db_ok":true,"models_loaded":true,"status":"ok"}`.

### `GET /api/ready` — `public.ready`
- **Auth:** none. **Response:** `{status:"ready", checks:{database,model_artifacts,schema}}`.

---

## Auth blueprint — `app/routes/auth.py`

### `POST /api/auth/login` — `auth.login`
- **Auth:** none. **Request:** `{username, password, organization?}`.
- **Response 200:** `{user, organization, csrf_token}` + session cookie (`SESSION_COOKIE_SECURE` per `_cookie_secure()`).
- **Errors:** 401 bad credentials, 429 lockout (`ESPS_LOGIN_MAX_ATTEMPTS=5`, `ESPS_LOGIN_LOCKOUT_SECONDS`).

### `POST /api/auth/logout` — `auth.logout`
- **Auth:** session + CSRF. Deletes session row, clears cookie. **Response:** `{ok:true}`.

### `GET /api/auth/me` — `auth.me`
- **Auth:** `login_required`. **Response:** `{user, organization, role, permissions}`.

### `POST /api/auth/switch-org` — `auth.switch_org`
- **Auth:** session + CSRF. **Request:** `{organization_id}` (must be a membership). Rebinds session org.

### `POST /api/auth/change-password` — `auth.change_password`
- **Auth:** session + CSRF. **Request:** `{current_password, new_password}`. Validates strength, rehashes.

### `GET /api/org/members` — `auth.list_org_members`
- **Auth:** session, org-scoped (`HR_ADMIN`+). **Response:** member list for current org.

### `POST /api/org/members` — `auth.create_org_member`
- **Auth:** session + CSRF, `HR_ADMIN`+. **Request:** `{username, password, role}` — role ∈ {HR_VIEWER, HR_OPERATOR, HR_ADMIN}.

### `PATCH /api/org/members/<id>` — `auth.update_org_member`
- **Auth:** session + CSRF, `HR_ADMIN`+. Update role/is_active.

### `DELETE /api/org/members/<id>` — `auth.remove_org_member`
- **Auth:** session + CSRF, `HR_ADMIN`+. Removes membership.

### `GET /api/admin/users` / `POST /api/admin/users/<id>/memberships`
- **Auth:** `SUPER_ADMIN` only. Cross-org user/membership administration.

### `GET /api/admin/organizations` / `POST /api/admin/organizations`
- **Auth:** `SUPER_ADMIN`. List/create orgs.

### `GET /api/admin/metrics` — `auth.admin_metrics`
- **Auth:** `SUPER_ADMIN`. **Response:** `_METRICS` counters (requests, predictions, bulk rows, errors).

### `GET /api/audit` — `auth.get_audit`
- **Auth:** `HR_ADMIN`+ org-scoped. **Response:** paginated `audit_events`.

---

## Bulk blueprint — `app/routes/bulk.py`

All job routes use **capability-token auth**: `token_hash` (SHA-256 of raw token) stored on `BulkJob`; raw token returned once at creation. Anonymous jobs allowed; authed jobs also org-scoped.

### `GET /api/bulk/template` — `bulk.bulk_template`
- **Auth:** none. **Response:** XLSX template download (`bulk.BULK_TEMPLATE_COLUMNS/NOTES`).

### `POST /api/bulk/validate` — `bulk.bulk_validate`
- **Auth:** none (rate-limited). **Request:** multipart file (CSV/XLSX ≤5MB).
- **Validation:** `_check_xlsx_zip` (zip-bomb guard `XLSX_MAX_UNCOMPRESSED=64MB`), `_check_df_limits` (≤5000 rows, ≤100 cols, ≤2000 chars/cell), `_validate_bulk_df` per-row.
- **Response:** `{valid, total_rows, errors:[{row, field, message}], preview}`.

### `POST /api/bulk/process` — `bulk.bulk_process`
- **Auth:** optional session (anon gets capability token). Rate: 20/min.
- **Request:** multipart file + optional scenario config.
- **Processing:** `_process_bulk_entries` — `ThreadPoolExecutor`, `BULK_CONCURRENCY=4`; per-row `prediction._predict_row`; india variant via `bulk_india._bulk_india_process`.
- **Response:** `{job_token, total_rows, valid_rows, invalid_rows, status_url}` — token shown once.

### `GET /api/bulk/jobs/<token>` — `bulk.bulk_job_detail`
- **Auth:** capability token. **Response:** `{filename, model_version, total/valid/invalid_rows, results[], errors[], summary, scenario, expires_at}`.

### `DELETE /api/bulk/jobs/<token>` — `bulk.bulk_job_delete`
- **Auth:** capability token. Deletes job row. `{ok:true}`.

### `POST /api/bulk/jobs/<token>/scenario` — `bulk.bulk_job_scenario`
- **Auth:** capability token + CSRF if authed. Rate: 120/min.
- **Request:** `{increment_pct, dept_increments{}, budget?, cap?, period:"monthly"|"annual"}`.
- **Response:** scenario result (payroll totals, per-dept, budget_exceeded) — arithmetic only, see doc 11.

### `GET /api/bulk/jobs/<token>/export` — `bulk.bulk_job_export`
- **Auth:** capability token. **Query:** `?format=xlsx|csv`. **Response:** file download via `export._export_xlsx/_export_csv` (formula-injection-safe `_safe_cell`).

---

## Static

### `GET /static/<path:filename>` — Flask built-in
- Serves `static/` only; path traversal blocked (verified by `test_security_hardening.test_sensitive_files_not_served` — `/static/../app.py` → 404).

## Error contract

All errors: `{"error": {"code": str, "message": str}}` via `_json_error`. Codes observed: `unauthorized`, `forbidden`, `not_found`, `validation`, `rate_limited`, `model_unavailable`, `csrf`, `payload_too_large`.
