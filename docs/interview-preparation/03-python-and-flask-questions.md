# IP-03 — Python & Flask Questions (Q&A)

*Format: simple answer → technical answer → source.*

## Python

**Q: What Python version does the project use?**
Local dev 3.14 (`.venv`), Vercel CPython 3.12.16 (runtime logs), CI-tested on 3.12. `PRODUCTION_DEPLOYMENT_GUIDE.md` says "3.12 CI-tested; 3.14 works locally."

**Q: How does the app load environment variables?**
`app/config.py` loads `.env` via dotenv at `BASE_DIR`; `os.environ.get` reads `ESPS_*` vars. `BASE_DIR = Path(__file__).resolve().parent.parent` anchors all repo-relative paths.

**Q: Why `Decimal` instead of `float` for money?**
`app/salary_utils.py` + `app/scenario.py` use `Decimal` for all salary/payroll math — float drift (0.1+0.2≠0.3) would corrupt payroll totals. `to_decimal`, `money_out`, `to_annual`, `to_monthly` wrap it.

**Q: What is PEP 562 lazy `__getattr__` and why used?**
`app/__init__.py` defines module `__getattr__` so `from app import predict` imports `app.main` only when accessed — keeps `import app` cheap and lets `migrations/env.py` import `app.db_models` without booting the Flask app.

**Q: How are threads used?**
`bulk.py` `ThreadPoolExecutor` + `BULK_SEM` semaphore (`BULK_CONCURRENCY=4`) bounds concurrent predictions inside one request. No background workers/daemons — cleanup is opportunistic.

**Q: How does the app handle mutable module state?**
`registry.active_version`/`active_meta` are *rebound* by `load_all()`; consumers read `registry.active_version` at call time (never `from`-import snapshots). `models{}` dict is mutated in place.

## Flask

**Q: Why Flask instead of FastAPI/Django?**
Server-rendered single page needs no API framework ceremony; Flask's simplicity + mature ecosystem (SQLAlchemy, Alembic, gunicorn) fit the workload. Documented choice.

**Q: What is the application factory pattern?**
`create_app(testing=False)` in `app/main.py` builds the `Flask` app: config, secret, `db.init_app`, middleware, `_ensure_schema`, `register_blueprints`. `app = create_app()` at module level for WSGI; tests call `create_app(testing=True)` for isolation.

**Q: What are Flask blueprints and how used here?**
`app/routes/{public,auth,bulk}.py` each define `bp = Blueprint(...)`; `register_blueprints(app)` (`routes/__init__.py`) mounts them. Endpoint names are namespaced (`public.predict`) — no `url_for` usage exists.

**Q: How are errors returned?**
`_json_error(status, code, message)` (`errors.py`) → `{"error":{"code","message"}}` JSON uniformly; handlers return `(jsonify, status)`.

**Q: How does Flask serve static/templates here?**
`Flask(__name__, template_folder=BASE_DIR/"templates", static_folder=BASE_DIR/"static")` — explicit absolute paths so it works regardless of cwd.

**Q: What middleware does `create_app` register?**
Security headers (CSP, nosniff, frame-options, referrer-policy), CORS (`flask_cors` + `ESPS_ALLOWED_ORIGINS`), `ProxyFix` (only if `ESPS_TRUSTED_PROXY`), rate-limit/CSRF/audit `before_request`/`after_request` handlers.

**Q: How does `SESSION_COOKIE_SECURE` work?**
`_cookie_secure()` (`config.py`): `ESPS_COOKIE_SECURE`=1→True, 0→False, unset→`request.is_secure` (Secure only over HTTPS).

**Q: How does the app know it's in production?**
`_validate_config`: `prod = ESPS_ENV=="production" or bool(VERCEL)` — Vercel auto-sets `VERCEL`, triggering fail-fast `ESPS_SECRET_KEY` requirement.

**Q: Why `app = create_app()` at module bottom?**
WSGI contract: `wsgi.py` does `from app import app` — the module-level instance is what gunicorn/Vercel serve.

## REST APIs

**Q: Is the API RESTful?**
Resource-oriented JSON endpoints under `/api/*`; not strictly HATEOAS — pragmatic REST. 29 routes verified.

**Q: How are request bodies validated?**
`_validate_predict_payload` (`validation.py`) — field whitelist, `_as_int`/`_as_float`/`_as_choice` coercion, range checks → 422 with per-field errors.

**Q: How are bulk uploads received?**
`multipart/form-data` file → `_read_upload` sniffs CSV vs XLSX → pandas DataFrame.

**Q: What HTTP status codes are used?**
200 OK, 201 created (members/orgs), 400 bad request, 401 unauthenticated, 403 forbidden, 404 not found, 405 method, 413 too large, 422 validation, 429 rate limit, 500/503 server/model unavailable.

**Q: How does pagination work on `/api/audit`?**
Org-scoped `audit_events` query with limit/offset (see `routes/auth.py:get_audit`).

**Q: Are responses consistent?**
Yes — JSON everywhere except `GET /` (HTML), template/export downloads (binary), and error envelope `{"error":{...}}`.

## Python advanced

**Q: What is `functools`/`threading` usage?**
`BULK_SEM = threading.Semaphore(BULK_CONCURRENCY)` bounds concurrent `_predict_row` calls; `_METRICS_LOCK` guards metric counters.

**Q: How are secrets generated?**
`secrets.token_hex(32)` for dev fallback key; `secrets.token_urlsafe` for bulk job tokens (`jobs._new_job_token`).

**Q: How is SHA-256 used?**
`token_hash` for sessions/jobs (raw token never stored), `_token_hash` for CSRF/session lookup, manifest artifact checksums.
