# IP-09 — Project-Specific Questions (50 Q&A)

*Every answer source-verified. Format: Q → concise answer → evidence.*

## Architecture & design

1. **Why Flask?** Server-rendered SPA needs no API ceremony; mature ecosystem (SQLAlchemy/Alembic/gunicorn); team familiarity. `app/main.py`.
2. **Why not FastAPI/Django?** Overkill for one page + JSON API; Flask's simplicity fits.
3. **Why a modular monolith, not microservices?** Right-sized workload; audit (`SOURCE_ARCHITECTURE_AUDIT.md`) rejected src-layout/microservices — path-anchored assets.
4. **What does `app/main.py` do now?** 233-line composition root: `create_app()` factory, middleware, `register_blueprints`. Was 2,619 lines pre-refactor.
5. **How is the app structured?** 18 modules + `routes/` (public/auth/bulk blueprints) + leaf/service layers — see doc 04/14.
6. **What are the three route blueprints?** `public` (predict/model/health), `auth` (login/org/admin/audit), `bulk` (upload/jobs/scenario/export).
7. **Why lazy `__init__.py` exports?** PEP 562 `__getattr__` — `from app import X` works without importing `app.main`; keeps Alembic `env.py` light (imports `app.db_models` only).
8. **How does `wsgi:app` survive the refactor?** `wsgi.py` → `from app import app` → `__getattr__` → `app.main` → `app = create_app()`. Contract unchanged.
9. **What entry points exist?** `wsgi:app` (gunicorn/Vercel), `python -m app` (dev+sweep CLI), `alembic` (env.py), `vercel.json`.
10. **How are cross-module calls kept patchable?** Module-attribute style (`prediction._predict_row`, `bulk._read_upload`) so monkeypatching the owning module propagates — preserved through refactor.

## Models & ML

11. **Why multiple model versions?** `registry.json` has `legacy`/`v2-ibm`/`india-salary` — runtime A/B + rollback via `ESPS_MODEL_VERSION`.
12. **Which model is active?** `v2-ibm` in `registry.json`; Vercel currently runs `india-salary` via env var.
13. **How does the app pick a model?** `ESPS_MODEL_VERSION` > `registry.json.active` → `active_models_dir()` → `load_all()`.
14. **What happens if a model artifact is missing/corrupt?** `_verify_model_manifest` raises → `load_all()` False → routes return 503 `model_unavailable`. Fail-closed.
15. **How is model integrity verified?** SHA256SUMS per-file sha256 + Ed25519 signature on manifest (`SHA256SUMS.sig`+`release.pub`) verified *before* `joblib.load`.
16. **Why Ed25519 sign the manifest?** Pickle = arbitrary code exec; signing proves artifacts came from the release process, not tampering.
17. **What is `india_common.py`?** Phase-4 shared contract (`_norm_text`, `MIN_TITLE_SUPPORT`, `EXP_BAND_MID_YEARS`, paths) so `india_infer` (runtime) doesn't import `india_pipeline` (trainer).
18. **How does India prediction work?** `resolve_title`→canonical+family, exp/seniority/city/industry buckets → 3 quantile regressors → q10/q50/q90 → conformal calibration → `salary_annual_inr`+range.
19. **What are salary intervals?** Quantile regression + split-conformal calibration → genuine prediction intervals (p10–p90), not confidence intervals. `calibration.json`.
20. **How is the salary unit handled?** `salary_utils.py` Decimal math; legacy=annual-unspecified, v2=monthly-USD, india=`inr_annual`; frontend renders per `salary_unit`.
21. **What does SHAP do here?** `TreeExplainer(attr_model)` → per-prediction feature contributions for attrition risk, shown in UI.
22. **Why is legacy kept if it's weak?** Rollback + pytest default (`conftest.py`); honestly documented ~zero skill in `legacy_meta.json`.
23. **How are models serialized?** `joblib.dump` → `.pkl`; contracts in `meta.json`/`preprocess.json`/`calibration.json`.
24. **What datasets train the models?** IBM HR (v2), synthetic attrition (legacy), India benchmarks+labour bureau (india), synthetic 50k augmentation — `data/`.
25. **How is job-title canonicalization done?** `_norm_text` aliases → `job_taxonomy.csv`; `MIN_TITLE_SUPPORT=5` else unsupported→422.

## Backend & API

26. **How does a prediction flow end-to-end?** Form→`POST /api/predict`→rate-limit→validate→`load_all`→`_predict_row`/`india_infer`→JSON→UI render.
27. **How does bulk upload work?** Template→validate (zip-guard+limits)→process (thread pool, 4 workers)→job token→poll→export.
28. **How are bulk jobs secured anonymously?** Capability token — `secrets.token_urlsafe`, `sha256` stored in `token_hash`, returned once, 30-min TTL.
29. **How does scenario modelling work?** `scenario._scenario_calc` — Decimal arithmetic: `cur*(1+pct/100)`, dept overrides, cap, budget → payroll totals. NOT ML.
30. **How does export prevent injection?** `export._safe_cell` escapes formula-leading chars.
31. **How does rate limiting work?** DB fixed-window counters (`rate_limits` table), per-IP/per-user, per-route limits.
32. **How does auth work?** Login→werkzeug hash→`Session` row (token_hash=sha256, csrf_token, expires_at)→cookie; `login_required`/`role_required`/`org_query`.
33. **What are the roles?** SUPER_ADMIN>HR_ADMIN>HR_OPERATOR>HR_VIEWER; org-scoped via memberships.
34. **How is CSRF enforced?** Per-session token → `X-CSRF-Token` header on mutations → constant-time compare.
35. **How are errors returned?** `_json_error` → `{"error":{code,message}}`; 422/401/403/404/413/429/503.

## Database & deployment

36. **What DB is used?** SQLite dev/default; PostgreSQL prod via `ESPS_DATABASE_URL`. SQLAlchemy+Alembic.
37. **Why does Vercel data disappear?** `/tmp/history.db` ephemeral; `ESPS_DATABASE_URL`→Postgres fixes.
38. **How are migrations handled?** Alembic head `0003_window_end`; `_ensure_schema` auto-upgrades on boot; legacy DBs stamped+backfilled.
39. **How is the DB pooled?** `engine_options` pool_size/overflow/recycle/timeout + `pool_pre_ping`.
40. **What tables exist?** 8: organizations, users, memberships, sessions, audit_events, history(dead), rate_limits, bulk_jobs.
41. **How is multi-tenancy enforced?** `organization_id` columns + `org_query()` + `get_org_resource()`.
42. **How is cleanup done?** `run_cleanup`/`_sweep_expired_jobs` — `_bounded_delete` batches for expired sessions/rate_limits/jobs/audit; CLI `python -m app sweep`.
43. **How is deployed to Vercel?** `vercel.json`→`@vercel/python`, `wsgi.py`, CPython 3.12, `/tmp` SQLite.
44. **How is production deployed?** `gunicorn -c gunicorn.conf.py wsgi:app` — preload_app, 3 workers, Postgres.
45. **What env vars are required?** `ESPS_SECRET_KEY` (prod, boot fails without); `ESPS_MODEL_VERSION`, `ESPS_DATABASE_URL`, `ESPS_ALLOWED_ORIGINS` recommended. 29 total in `.env.example`.
46. **How do you roll back a deployment/model?** Git revert / `ESPS_MODEL_VERSION` env change.
47. **What CI runs?** ci.yml (pytest+PG+artifact+dep-audit), e2e.yml (playwright+isolation), security.yml (bandit+pip-audit+secret-scan+integrity) — 8 required checks.
48. **How many tests?** 232 pytest + 20 Playwright + 11 isolation + 14 PG-compat — all green.
49. **How is the frontend built?** No framework — `templates/index.html` + `static/app.js` (826 lines) + `history.js` (IndexedDB) + Chart.js/Tailwind CDN.
50. **What is browser-local history?** `history.js` IndexedDB — anonymous predictions persist per-browser, never touch server.
