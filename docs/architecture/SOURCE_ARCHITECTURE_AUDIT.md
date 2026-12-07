# Source-Based Architecture Audit — Employee Salary Prediction

**Status:** READ-ONLY audit. No files moved, renamed, deleted, or modified.
**Audited commit:** `49f786b8c4715416d012b6198c49f462175991f0` (`main`)
**Branch/tree at audit time:** `integration/canonical-main`, clean working tree, in sync with `origin/main`.
**Method:** direct source inspection of every module listed below; no reliance on prior reports.

Labels used throughout: **[V]** verified fact · **[R]** architectural recommendation · **[A]** assumption · **[U]** unresolved question.

---

## 1. Current architecture assessment

### 1.1 What the system actually is

[V] A single-process Flask monolith serving a public salary-prediction web app:

- **Web/API layer:** one 2,619-line module (`app/main.py`) containing all routes, middleware, business logic, ML orchestration, file parsing, exports, background cleanup, metrics, schema bootstrap, and CLI-free factory wiring.
- **Persistence:** SQLAlchemy + Alembic over SQLite (dev) or PostgreSQL (prod) — orgs, users, memberships, sessions, audit events, bulk jobs, rate-limit counters, plus a dormant `history` table.
- **ML layer (`ml/`):** three registered models — `legacy`, `v2-ibm` (attrition + salary), `india-salary` (three quantile regressors). Signed artifact manifest (SHA256SUMS + optional Ed25519).
- **Frontend:** one Jinja template, two vanilla-JS files, CDN Tailwind/Chart.js, IndexedDB for client-side history.
- **Ops:** gunicorn + `wsgi.py`, Vercel catch-all → `wsgi.py`, GitHub Actions (ci / security / e2e).

### 1.2 Verified strengths

- [V] Clean DB module (`app/db_models.py`, 186 lines): models + engine/URI helpers only.
- [V] Clean money domain module (`app/salary_utils.py`, 126 lines): pure Decimal utilities, no I/O.
- [V] Lazy `app/__init__.py` (PEP 562) correctly prevents `app.db_models` imports from booting the app — required for Alembic `env.py`.
- [V] Fail-closed model integrity: SHA256SUMS verified before unpickle; optional Ed25519 signature; unsigned/altered artifacts rejected.
- [V] Security posture is real, not cosmetic: hashed sessions, CSRF on mutations, role hierarchy, org scoping, atomic DB rate limits, ephemeral capability-token bulk jobs, upload bomb/zip-slip guards, parameterized queries throughout.
- [V] Schema bootstrap handles fresh DB, pre-tenancy DB, and managed DB correctly (Alembic stamp baseline → upgrade).
- [V] Public prediction works anonymously; bulk jobs are TTL'd, token-gated, org-scoped.

### 1.3 Verified weaknesses

- [V] **`app/main.py` is a god module.** ~123 module-level functions/classes plus a 32-route `create_app()` closure. It mixes at least nine distinct responsibilities (see §3 inventory).
- [V] **Module-level side effects at import:** dotenv load, logging config, `app = create_app()` → DB engine creation + Alembic upgrade + admin seed **on import**. Importing `app.main` mutates global state; tests rely on this.
- [V] **Mutable module globals:** `models` dict, `active_version`, `active_meta`, `_LAST_JOB_SWEEP`, `_METRICS` + lock, `BULK_SEM`. Not per-app-instance safe (fine for single-app deployment; a latent trap for multi-app factories).
- [V] **Production inference depends on the training module:** `ml/india_infer.py` does `from ml import india_pipeline as ip` for `_norm_text`, `MIN_TITLE_SUPPORT`, `PROCESSED`. Runtime code transitively imports the full training pipeline.
- [V] **`PredictionHistory` is dead weight:** model + `history` table + migration columns exist; no route reads or writes it (server-side history intentionally removed; client uses IndexedDB). Kept only for schema compatibility.
- [V] **`ml_results/` is a runtime dependency, not just evidence:** `/api/model` reads `ml_results/interval_validation.json` at request time. Location is load-bearing.
- [V] **Monkeypatch surface is module-identity-bound:** tests patch `app.main` attributes (`run_cleanup`, `_predict_row`, `MODELS_PATH`, rate-limit constants). Any decomposition must preserve these names or update the ~8 patch sites.
- [V] **Two bulk pipelines in one file:** standard (IBM schema) and India (job-title schema) bulk paths share upload parsing but diverge completely after row mapping — natural split seam already exists (`_bulk_*` vs `_bulk_india_*`).

---

## 2. Complete current directory tree (tracked, post-`49f786b`)

```
.github/workflows/{ci,security,e2e}.yml
app/{__init__.py, __main__.py, main.py, db_models.py, salary_utils.py}
alembic.ini
data/{raw,processed,synthetic}/*.csv            # 10 CSVs total
docs/{architecture,deployment,security,salary,ml,backend,frontend,release}/
e2e/{run_e2e,bench_perf,pg_compat,profile_isolation}.py
migrations/{env.py,versions/0001_initial_schema,0002_phase2_tenancy,0003_rate_limit_window_end}.py
ml/{__init__.py,india_infer.py,india_pipeline.py,train_eval.py,datasets.py,synthetic_generator.py,phase3_audit.py,artifact_signing.py}
ml_results/{ATTRITION.txt,calibration.json,interval_validation.json,phase3_*.json}
models/{registry.json,attr_model.pkl,sal_model.pkl,scaler.pkl,label_enco*.pkl,legacy_meta.json,SHA256SUMS,manifest.sig,release.pub,v2/,india_candidate/}
research/Capstone Project.ipynb
scripts/{verify_artifacts.py,release/*.sh}
static/{app.js,history.js,salary_banner.jpg}
templates/index.html
tests/{conftest.py,test_*.py ×14}
wsgi.py, gunicorn.conf.py, vercel.json
requirements.txt, requirements-dev.txt, .env.example, .gitignore, README.md
```

Local-only (untracked): `instance/`, `history.db` (legacy runtime DBs), `.env`, `.venv/`.

---

## 3. `app/main.py` — complete inventory

[V] All items below verified by direct read. Line numbers approximate at `49f786b`.

### 3.1 Module-level constants & config (L~32–130)

`BASE_DIR` (repo root anchor), model dir paths, `REGISTRY_PATH`, DB/URI defaults, security limits (`API_RATE_LIMIT`, `PREDICT_RATE_LIMIT`, `LOGIN_RATE_LIMIT`, `BULK_*`, `MAX_BULK_ROWS/COLS/CELL_CHARS`, `XLSX_MAX_*`, `MAX_UPLOAD_BYTES`, `SESSION_IDLE_HOURS`, `SESSION_HOURS`, `BULK_JOB_TTL_MINUTES`, `CLEANUP_*`), `ROLES`/`ROLE_RANK`, CSRF config, `ALL_APP_FIELDS`, `FEATURE_LABELS`, `PAY_PERIODS`, `BULK_TEMPLATE_COLUMNS/NOTES`, `COLUMN_RENAMES`, `BASELINE_REVISION`, `_METRICS`, `_LAST_JOB_SWEEP`, `BULK_SEM`.

### 3.2 Bootstrap / infra functions

| Function | Responsibility |
|---|---|
| `_load_dotenv`, `_JsonFormatter`, `_configure_logging` | env file loading, JSON log formatter, logging setup |
| `_db_uri`, `_cookie_secure` | DB URI resolution, cookie flag |
| `_alembic_config`, `_alembic_upgrade`, `_alembic_stamp`, `_ensure_schema` | Alembic programmatic upgrade/stamp + legacy-schema bridge |
| `_validate_config` | prod safety checks (secret key, ephemeral SQLite, PG warning, numeric env parsing) |
| `_migrate_schema`, `_default_org`, `_ensure_model_columns`, `_migrate_legacy_users`, `_seed_admin` | legacy/pre-tenancy DB upgrades + first-admin seed |

### 3.3 Model registry & loading

`load_registry` · `active_models_dir` · `active_feature_fields` · `active_categories` · `JOB_FAMILIES` · `_verify_model_manifest` (SHA256SUMS + optional Ed25519 via `ml.artifact_signing`) · `load_all` (dispatches standard joblib bundle or `ml.india_infer`) · globals `models`, `active_version`, `active_meta`.

### 3.4 HTTP/security helpers

`_json_error` · `_err` · `_rate_limited` · `_client_ip` · `_rate_window_end` · `rate_allow` / `rate_peek` / `rate_reset_prefix` (atomic DB upsert on `rate_limits`) · `audit` · `_token_hash` · `_resolve_session` (before_request populates `g.user/g.org/g.org_id/g.membership/g.session`) · `login_required` · `has_role` · `role_required` · `org_query` · `get_org_resource` · `require_csrf` · `_rate_subject` · `_new_job_token` · `_get_temp_job`.

### 3.5 Validation

`_as_int` · `_as_float` · `_as_choice` · `_validate_predict_payload` (field allowlist, types, ranges, category checks against active model).

### 3.6 Prediction services

`_encode_row` (DataFrame row → model vector) · `_predict_row` (attrition + salary + salary bands + intervals) · `_india_active` · `_shap_explanation` (lazy `shap` import).

### 3.7 Bulk pipeline (standard model)

`_check_xlsx_zip` (zip-bomb guards) · `_check_df_limits` · `_read_upload` (CSV/XLSX → DataFrame) · `_bulk_row_to_payload` · `_row_is_blank` · `_validate_bulk_df` · `_stats` · `_process_bulk_entries` · `_bulk_summary` · `_dept_stats` · `_scenario_calc` (raise-planning math) · `_safe_cell` · `_export_headers` · `_export_xlsx` · `_export_csv`.

### 3.8 Bulk pipeline (India model)

`_bulk_india_rows` · `_bulk_india_validate` · `_bulk_india_process` — separate schema (Job_Title→canonical taxonomy, INR annual salary, p10/p90 bands, market-observation counts).

### 3.9 Ephemeral jobs, cleanup, metrics

`BULK_SEM` (thread cap) · `run_cleanup` · `_bounded_delete` · `_maybe_sweep_jobs` · `_sweep_expired_jobs` · `_METRICS`/`_metric_inc`.

### 3.10 `create_app()` — middleware & routes

**Middleware:** `before_request` — request-id, global rate limit, session resolution, CSRF guard (4 handlers); `after_request` — security headers, request-id header, access log + request metrics (3 handlers). Conditional `ProxyFix`, CORS with credentials. Startup: `_ensure_schema()` + `_seed_admin()`.

**Routes (32):**

| Group | Routes |
|---|---|
| Pages | `GET /` |
| Auth | `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`, `POST /api/auth/switch-org`, `POST /api/auth/change-password` |
| Org members | `GET/POST /api/org/members`, `PATCH/DELETE /api/org/members/<id>` |
| Admin | `GET /api/admin/users`, `GET/POST /api/admin/organizations`, `POST /api/admin/users/<id>/memberships` |
| Audit | `GET /api/audit` |
| Predict | `POST /api/predict`, `POST /api/bulk_predict` (legacy single-shot) |
| Model/meta | `GET /api/model`, `GET /api/analytics/summary` |
| Bulk | `GET /api/bulk/template`, `POST /api/bulk/validate`, `POST /api/bulk/process`, `GET/DELETE /api/bulk/jobs/<token>`, `POST /api/bulk/jobs/<token>/scenario`, `GET /api/bulk/jobs/<token>/export` |
| Ops | `GET /api/health`, `GET /api/ready`, `GET /api/admin/metrics` |

Module ends with `app = create_app()`.

---

## 4. Module dependency graph (verified)

```
wsgi.py ──► app/__init__ (lazy) ──► app.main ──► app.db_models, app.salary_utils
                │                        ├──(lazy) ml.india_infer ──► ml.india_pipeline  ⚠ runtime→training
                │                        └──(lazy) ml.artifact_signing
migrations/env.py ──► app.db_models            (deliberately NOT app.main)
tests/e2e ──► app (public API) + app.main (monkeypatch) + ml.* (dev modules)
scripts/verify_artifacts.py ──► ml.artifact_signing, file checks
gunicorn ──► wsgi:app ; vercel.json ──► wsgi.py ; alembic.ini ──► migrations/
```

- [V] **No import cycles today.** The lazy `__init__` is load-bearing.
- [V] `ml/india_infer → ml/india_pipeline` is the only architecturally backwards edge (runtime inference importing training code for `_norm_text`, `MIN_TITLE_SUPPORT`, `PROCESSED`).
- [V] `app.main → ml.*` imports are function-local (lazy) — deliberate, keeps cold start lighter and avoids loading pandas/joblib unless the active model needs it.

---

## 5. ML architecture audit

| Model | Registry entry | Artifacts | Trainer | Inferencer | Notes |
|---|---|---|---|---|---|
| `legacy` | `models/` | `attr_model.pkl`, `sal_model.pkl`, `scaler.pkl`, `label_encoder*.pkl`, `legacy_meta.json` | legacy `train.py` (removed); evidence in `ml_results/` | `_predict_row` + `_encode_row` in `main.py` | salary holdout skill ≈ 0 (documented) |
| `v2-ibm` | `models/v2/` | joblib bundle + `meta.json` | `ml/train_eval.py --deploy` | same `_predict_row` path (schema from `meta.json`) | active model |
| `india-salary` | `models/india_candidate/` | `salary_q{10,50,90}.pkl`, `meta.json`, `preprocess.json`, `calibration.json`, `job_taxonomy.csv` | `ml/india_pipeline.py run_all` | `ml/india_infer.py` | kind=`india_salary`; no attrition |

- [V] Feature contracts are data-driven: `models/registry.json` + per-model `meta.json` (`feature_fields`, `categorical`, `target`, `kind`) — `_encode_row`/`active_feature_fields` consume them.
- [V] Integrity: every artifact dir has `SHA256SUMS`; root has `manifest.sig` (Ed25519, optional verification via `ESPS_MODEL_SIG_PUBLIC_KEY` or bundled `release.pub`) + `release.pub`. `calibration.json`'s `"phase":"phase-3"` field is inside the signed manifest — immutable.
- [V] `ml/india_infer.py` is the only production inference module outside `app/`; everything else in `ml/` is dev/release tooling.
- [R] Extract the three shared preprocessing symbols (`_norm_text`, `MIN_TITLE_SUPPORT`, `PROCESSED`) that `india_infer` borrows from `india_pipeline` into a small shared module (e.g. `ml/india_features.py`) so production inference stops importing the trainer. **Medium value, low risk** — do in a later phase; not blocking.
- [U] Whether `legacy` artifacts are still needed at runtime: registry lists it, tests exercise it, but it's not selectable via `MODEL_VERSION` in any documented flow. Keep — removal is a product decision, not structural.

---

## 6. Frontend & QA audit

**Frontend [V]:** `templates/index.html` (561 lines, all tabs in one page) + `static/app.js` (826 lines, all API calls + chart + bulk workflow state) + `static/history.js` (73 lines, IndexedDB) + `salary_banner.jpg`. Tailwind + Chart.js via CDN; no build step. Cohesive but `app.js` is approaching the same monolith pattern as `main.py` — splitting per tab is possible but **low priority** (single page, single author, no framework).

**Tests [V]:** `tests/` = `conftest.py` (app/client/AuthClient fixtures) + 14 files / 232 tests, all flat:

| File | Nature |
|---|---|
| `test_backend.py` | infra: cleanup, schema, metrics, jobs |
| `test_predict.py` | API: single predict contract |
| `test_bulk.py`, `test_bulkplan.py` | API: bulk upload/validate/process/export/scenario |
| `test_model_versions.py` | registry/version selection |
| `test_models.py` | model artifact loading |
| `test_salary_correctness.py` | money/period correctness |
| `test_security_hardening.py` | rate limits, upload guards, manifest |
| `test_public_security.py` | anonymous access, headers, CSRF |
| `test_admin_auth.py` | RBAC |
| `test_history_rbac.py` | org scoping/isolation |
| `test_india_infer.py`, `test_india_pipeline.py` | ML inference/training |
| `test_ml_reliability.py` | ML integrity/reliability |

**e2e/ [V]:** `run_e2e.py` (Playwright, 20 tests), `profile_isolation.py` (11, browser profile isolation), `pg_compat.py` (14, real PG16), `bench_perf.py` (perf baseline).

**[R] Test reorganization (optional, phase 2+):** group into `tests/unit|api|security|ml/` — but `conftest.py` must stay importable (`from conftest import AuthClient` is used; subdirs would need `tests` on `sys.path` or fixture-ized helpers). Low urgency; flat `test_*.py` is honest and works.

---

## 7. Data & documentation audit

- [V] `data/` is clean: `raw/` (source CSVs incl. `Salary_Data.csv`, `ibm_hr_attrition.csv`), `processed/` (canonical training frames), `synthetic/` (generated). No duplicates remain.
- [V] `ml_results/` holds signed evidence JSONs + `ATTRITION.txt` — **and is read at runtime by `/api/model`** (`interval_validation.json`). It is a runtime asset; keep at root (moving it breaks the endpoint + tests + docs).
- [V] `models/` is release-signing territory — untouched by any proposal.
- [V] Docs are already subject-organized (`architecture/ deployment/ security/ salary/ ml/ backend/ frontend/ release/`). `docs/architecture/` holds both living architecture docs and point-in-time audit reports — acceptable; a `docs/architecture/audits/` subfolder could separate them but is cosmetic.
- [V] `research/Capstone Project.ipynb` is correctly placed.

---

## 8. Deployment & release safety inventory

| Concern | Current mechanism | Decomposition impact |
|---|---|---|
| WSGI entry | `wsgi.py` → `from app import app` | None if `app/__init__` keeps exporting `app` |
| Gunicorn | `gunicorn.conf.py`, `preload_app=True` | None |
| Vercel | `vercel.json` → `wsgi.py` catch-all | None |
| `python -m app` | `app/__main__.py` (dev server + `sweep`) | None |
| Alembic | `alembic.ini` → `migrations/`; `env.py` → `app.db_models` only | **Must not** make `env.py` import the app package eagerly — keep lazy `__init__` |
| DB | `ESPS_DATABASE_URL` > `ESPS_DB_PATH` > `instance/history.db` default; SQLite+PG | None |
| Model artifacts | `models/` + `registry.json` + `SHA256SUMS` + `manifest.sig` + `release.pub` | None — paths anchored by `BASE_DIR` |
| Env vars | ~25 `ESPS_*` (see `.env.example`) | None |
| Anonymous predict | `POST /api/predict` public + rate-limited | Preserve route + guards |
| Bulk capability token | ephemeral `BulkJob.token_hash`, TTL, org-scoped | Preserve |
| IndexedDB history | `static/history.js`, client-only | None |

---

## 9. Proposed target architecture

### 9.1 Layout decision — evaluated, not assumed

**Option A — full `src/` layout** (`src/salary_prediction/{web,services,domain,database,ml_runtime,security,config}`): rejected as primary recommendation. [R] Reasons: (1) `models/`, `templates/`, `static/`, `migrations/`, `data/`, `ml_results/` are repo-level assets already correctly placed — `BASE_DIR` anchors them all; a src move would either split assets from code or force moving signed artifacts/templates (high risk, zero functional gain). (2) Entry points (`wsgi.py`, `vercel.json`, `alembic env.py`, tests, e2e) all key off `app` — a rename to `salary_prediction` touches every one. (3) The real defect is **intra-module size**, not package location.

**Option B — decompose `app/main.py` inside the existing `app/` package** [R, recommended]: keeps every entry point, path anchor, and import surface stable while fixing the actual problem — one 2,619-line module doing nine jobs.

**Option C — do nothing structurally:** rejected; the user explicitly wants decomposition and the file genuinely violates SRP.

### 9.2 Exact recommended tree (delta only — unchanged dirs omitted)

```
app/
  __init__.py            # lazy public API — UNCHANGED mechanism, extended export map
  __main__.py            # UNCHANGED
  main.py                # create_app() factory + middleware + blueprint registration (~350 lines)
  config.py              # constants, env/dotenv, logging, _validate_config
  db_models.py           # UNCHANGED
  salary_utils.py        # UNCHANGED
  registry.py            # model registry, manifest/signature verify, load_all, active_* helpers
  ratelimit.py           # rate_allow/peek/reset, _rate_window_end, _client_ip, _rate_limited, _rate_subject
  security.py            # audit, _token_hash, _resolve_session, login/role decorators, org scoping, CSRF
  schema.py              # _ensure_schema, alembic helpers, legacy migrations, _seed_admin, _default_org
  validation.py          # _err, _as_int/_as_float/_as_choice, _validate_predict_payload
  errors.py              # _json_error (shared HTTP error helper)
  prediction.py          # _encode_row, _predict_row, _india_active, _shap_explanation
  bulk.py                # upload parsing, df guards, standard-model bulk pipeline, _stats/_dept_stats
  bulk_india.py          # India-model bulk pipeline (_bulk_india_*)
  scenario.py            # _scenario_calc
  export.py              # _safe_cell, _export_headers, _export_xlsx, _export_csv
  jobs.py                # ephemeral BulkJob token store, _get_temp_job, _new_job_token
  maintenance.py         # run_cleanup, _bounded_delete, sweep, _METRICS/_metric_inc
  routes/
    __init__.py          # register_blueprints()
    public.py            # /, /api/predict, /api/bulk_predict, /api/model, /api/analytics, /api/health, /api/ready
    auth.py              # /api/auth/*, /api/org/members*, /api/admin/*, /api/audit
    bulk.py              # /api/bulk/*
```

`ml/`, `models/`, `data/`, `migrations/`, `templates/`, `static/`, `tests/`, `e2e/`, `scripts/`, `docs/`, `ml_results/`, all root configs — **unchanged locations**.

### 9.3 `main.py` function-to-module extraction matrix

| Current location (`app/main.py`) | Target module | Risk |
|---|---|---|
| Constants block, `_load_dotenv`, `_JsonFormatter`, `_configure_logging`, `_validate_config`, `_db_uri`, `_cookie_secure` | `app/config.py` | Low — pure moves; `_validate_config` called in factory |
| `load_registry`, `active_*`, `JOB_FAMILIES`, `_verify_model_manifest`, `load_all`, `models/active_version/active_meta` globals | `app/registry.py` | **Medium** — globals become module state; `load_all` patching in tests must target `app.registry` or keep re-export |
| `_client_ip`, `_rate_window_end`, `rate_allow/peek/reset_prefix`, `_rate_limited`, `_rate_subject` | `app/ratelimit.py` | Low-Med — `PREDICT_RATE_LIMIT`/`API_RATE_LIMIT` are patched via `appmod`; constants must be read dynamically or patch sites updated |
| `audit`, `_token_hash`, `_resolve_session`, `login_required`, `has_role`, `role_required`, `org_query`, `get_org_resource`, `require_csrf` | `app/security.py` | Low — decorators unchanged; `g`-based |
| `_json_error`, `_err` | `app/errors.py` (+ `_err`→`validation.py` or keep together) | Low |
| `_ensure_schema`, `_alembic_*`, `_migrate_schema`, `_ensure_model_columns`, `_migrate_legacy_users`, `_seed_admin`, `_default_org`, `COLUMN_RENAMES` | `app/schema.py` | Medium — startup-order sensitive; `env.py` must still avoid importing it |
| `_as_int`, `_as_float`, `_as_choice`, `_validate_predict_payload` | `app/validation.py` | Low |
| `_encode_row`, `_predict_row`, `_india_active`, `_shap_explanation` | `app/prediction.py` | **Medium-High** — `appmod._predict_row` is monkeypatched in `test_ml_reliability.py`; route must call through a stable alias or patch site updated |
| `_check_xlsx_zip`, `_check_df_limits`, `_read_upload`, `_bulk_row_to_payload`, `_row_is_blank`, `_validate_bulk_df`, `_stats`, `_process_bulk_entries`, `_bulk_summary`, `_dept_stats`, `BULK_TEMPLATE_*`, `BULK_SEM` | `app/bulk.py` | Low-Med — `MAX_BULK_COLS`, `XLSX_MAX_UNCOMPRESSED` patched via `appmod` |
| `_bulk_india_rows`, `_bulk_india_validate`, `_bulk_india_process` | `app/bulk_india.py` | Low |
| `_scenario_calc` | `app/scenario.py` | Low (imported directly by tests) |
| `_safe_cell`, `_export_headers`, `_export_xlsx`, `_export_csv` | `app/export.py` | Low |
| `_new_job_token`, `_get_temp_job` | `app/jobs.py` | Low |
| `run_cleanup`, `_bounded_delete`, `_maybe_sweep_jobs`, `_sweep_expired_jobs`, `_METRICS`, `_metric_inc`, `_LAST_JOB_SWEEP` | `app/maintenance.py` | **Medium** — `appmod.run_cleanup` monkeypatched in `test_backend.py` |
| 32 route handlers | `app/routes/{public,auth,bulk}.py` as Flask Blueprints | **Medium-High** — handlers close over `app` only for `app.config["SESSION_COOKIE_SECURE"]` (→ `current_app.config`); decorators (`login_required` etc.) import from `app.security`; blueprint url registration must preserve exact paths/methods |
| `create_app`, middleware (before/after_request), `app = create_app()` | stays in `app/main.py` | Low — becomes the composition root |

### 9.4 Migration risk register

| # | Risk | Severity | Mitigation |
|---|---|---|---|
| 1 | Monkeypatch targets (`appmod.X`) silently stop affecting moved code | **High** | Keep `app/main.py` re-exporting moved names (`from .registry import load_all` etc.); where tests patch a name that routes now resolve in another module, update the ~8 patch sites to the new module path — assertions unchanged |
| 2 | `app/__init__.py` lazy map must cover ~30 re-exported names incl. underscore helpers | Medium | Extend `_EXPORT_MODULES`/explicit map; add an import-sweep test |
| 3 | Blueprint registration order vs. middleware/`g` population | Medium | Register blueprints inside `create_app` after middleware setup; `before_request` order preserved |
| 4 | `migrations/env.py` regression (nested-Alembic bug class) | Medium | `env.py` keeps importing only `app.db_models`; never import `app.main`/`app.routes` from it; re-run fresh `upgrade head` |
| 5 | Circular imports between new modules (security↔ratelimit↔validation) | Medium | Enforce DAG: `errors` → `validation`/`ratelimit`/`security`/`registry` → `prediction`/`bulk*`/`export`/`scenario` → `routes` → `main` |
| 6 | Rate-limit constants patched at `appmod` but read at call time in `ratelimit.py` | Medium | Read constants via module attribute at call time (already the pattern) and update patch sites |
| 7 | `ml_results/interval_validation.json` runtime read | Low | Path anchored by `BASE_DIR` — unchanged |
| 8 | Vercel/serverless cold-start behavior | Low | Import graph gets wider but lazy `ml.*` imports preserved; verify `/api/health` on deploy (unverifiable locally) |

### 9.5 Recommended implementation phases

1. **Phase A — leaf modules (lowest risk):** `errors.py`, `config.py`, `validation.py`, `scenario.py`, `export.py`, `jobs.py`, `maintenance.py`. Move + re-export; run pytest.
2. **Phase B — services:** `registry.py`, `ratelimit.py`, `security.py`, `schema.py`, `prediction.py`, `bulk.py`, `bulk_india.py`. Update patch sites.
3. **Phase C — routes → blueprints:** `routes/public.py`, `routes/auth.py`, `routes/bulk.py`; `main.py` shrinks to factory+middleware.
4. **Phase D — ML boundary cleanup (optional):** extract shared india preprocessing; consider `ml/` prod/dev split documentation.
5. **Each phase:** full validation gate (pytest 232, e2e 20, isolation 11, pg_compat 14, verify_artifacts, bandit) before proceeding.

---

## 10. Unresolved questions

- [U] Is `PredictionHistory`/`history` table intentionally retained for downgrade compatibility, or can it be dropped in a future migration? (Product decision.)
- [U] Should `ml_results/` stay at repo root as a runtime asset, or move under `ml/results/` with a path update? Current placement is load-bearing; moving is cosmetic churn.
- [U] Is the `legacy` model required for rollback, or can it be retired? Affects whether `models/` root artifacts stay.
- [U] Appetite for blueprint refactor vs. thinner "services + routes-in-main" intermediate step — blueprints are cleaner but Phase C is the riskiest.

---

## 11. Bottom line

[V] The repository is **structurally sound at the top level** (data/, models/, migrations/, docs/, tests/, e2e/ are all correctly placed) and **unsound inside `app/main.py`**, which is a 2,619-line module mixing config, logging, model registry, security, schema migration, validation, two prediction services, two bulk pipelines, exports, jobs, cleanup, metrics, and 32 routes.

[R] The correct refactor is **Option B**: decompose `main.py` into ~15 focused modules inside the existing `app/` package, convert routes to three blueprints, and keep every external entry point (`wsgi:app`, `python -m app`, `alembic`, `vercel.json`, gunicorn, all `from app import …` consumers) byte-for-byte compatible. No `src/` layout, no artifact/template/static moves, no test deletion.

**Awaiting explicit approval before any implementation.**
