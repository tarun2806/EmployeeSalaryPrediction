# 13 — Deployment & Environment Configuration

*Demo deployment only — Vercel serverless. Production path (Gunicorn + Postgres) documented but not deployed.*

## How it deploys

```mermaid
flowchart LR
    PUSH["git push main"] --> BUILD["Vercel build<br/>@vercel/python → CPython 3.12"]
    BUILD --> PIP["pip install -r requirements.txt<br/>(31 packages cached)"]
    PIP --> FN["serverless function<br/>entry: wsgi.py"]
    FN --> COLD["cold start:<br/>from app import app → create_app()"]
    COLD --> VAL{"_validate_config()<br/>ESPS_SECRET_KEY set?"}
    VAL -->|no| X["RuntimeError → 500<br/>(observed before env fix)"]
    VAL -->|yes| RUN["Flask app serves requests"]
```

- **WSGI entry:** `wsgi.py` → `from app import app` → `app/__init__.py::__getattr__` → `app.main` → `app = create_app()`. Stable contract preserved through refactor.
- **`vercel.json`:** `{"builds":[{"src":"wsgi.py","use":"@vercel/python"}], "routes":[{"src":"/(.*)","dest":"wsgi.py"}]}` — every request hits the Flask function (static files served by Flask, not Vercel CDN).
- **Python:** Vercel uses CPython 3.12.16 (from runtime logs); local dev 3.14 — all deps compatible.
- **Build:** deps installed at deploy time ("Runtime dependencies installed in 1.53s", cached).

## Cold-start & runtime behavior

- `create_app()` runs `_validate_config()` → requires `ESPS_SECRET_KEY` when `VERCEL` env present (auto-set by platform).
- Model artifacts load **lazily** on first `load_all()` (~4s sklearn warmup) — every cold start pays this.
- `/tmp/history.db` — ephemeral SQLite (see doc 09).
- `joblib` warns "serial mode" (no `/dev/shm`) — harmless.

## Environment-variable reference (verified against `.env.example` + `config.py`)

| Variable | Purpose | Required? | Default/Example | Secret? |
|---|---|---|---|---|
| `ESPS_SECRET_KEY` | Flask session/CSRF signing | **Prod: YES** (boot fails) | `openssl rand -hex 32` | ✅ |
| `ESPS_ENV` | `production` triggers prod checks | No | `production` | — |
| `ESPS_MODEL_VERSION` | Override `registry.json.active` | No | `v2-ibm` / `india-salary` / `legacy` | — |
| `ESPS_DATABASE_URL` | SQLAlchemy URI (Postgres/SQLite) | No (demo) | `postgresql+psycopg://...` | ✅ |
| `ESPS_DB_PATH` | SQLite file path override | No | `history.db` | — |
| `ESPS_COOKIE_SECURE` | Force Secure cookie: 1/0/unset=auto | No | unset | — |
| `ESPS_TRUSTED_PROXY` | Enable ProxyFix for X-Forwarded-* | No | unset | — |
| `ESPS_ALLOWED_ORIGINS` | CORS allowlist | No | your domain | — |
| `ESPS_SESSION_HOURS` | Session TTL | No | 12 | — |
| `ESPS_SESSION_IDLE_MINUTES` | Idle timeout | No | 120 | — |
| `ESPS_LOGIN_MAX_ATTEMPTS` / `ESPS_LOGIN_LOCKOUT_SECONDS` | Brute-force lockout | No | 5 / — | — |
| `ESPS_MODEL_SIGNING_PUBKEY` | Override release.pub path/content | No | bundled `release.pub` | — |
| `ESPS_GUNICORN_*` (BIND/WORKERS/TIMEOUT/LOG_LEVEL/MAX_REQUESTS) | gunicorn tuning | No | see `gunicorn.conf.py` | — |
| `ESPS_BULK_CONCURRENCY` | Bulk thread pool size | No | 4 | — |
| `ESPS_BULK_JOB_TTL_MINUTES` | Bulk job expiry | No | 30 | — |
| `ESPS_CLEANUP_*_BATCH`, `ESPS_RATE_RETENTION_SECONDS`, `ESPS_AUDIT_RETENTION_DAYS` | Cleanup tuning | No | see config | — |
| `ESPS_DB_POOL_SIZE/OVERFLOW/RECYCLE/TIMEOUT` | SQLAlchemy pool | No | engine_options | — |
| `ESPS_LOG_FORMAT` | json vs text logs | No | text | — |
| `ESPS_DEFAULT_ORG_NAME` | Seed org name | No | default | — |
| `ESPS_ADMIN_PASSWORD` | Seed admin password (first run) | Setup only | — | ✅ |

## Production path (documented, NOT deployed)

```bash
ESPS_ENV=production \
ESPS_DATABASE_URL='postgresql+psycopg://user:pass@host:5432/esps?sslmode=require' \
ESPS_SECRET_KEY='<long random>' \
ESPS_TRUSTED_PROXY=1 \
gunicorn -c gunicorn.conf.py wsgi:app
```

`gunicorn.conf.py`: `preload_app=True` (model warmup once in master, workers fork COW), `workers=3`, `timeout=60`, `max_requests=500` — all `ESPS_GUNICORN_*` overridable.

## Current demo configuration (verified live)

- Vercel project `employeesalaryprediction` → `employeesalaryprediction-delta.vercel.app`.
- `ESPS_SECRET_KEY` set (user-configured) → boot succeeds.
- `ESPS_MODEL_VERSION=india-salary` set → `/api/model` reports `active_version: "india-salary"`.
- No `ESPS_DATABASE_URL` → ephemeral `/tmp/history.db` (warning logged, demo-acceptable).
- Verified live: `/api/health` 200, `/api/ready` 200, `/api/model` 200, `/api/predict` 200 (₹16.25L SWE/Bengaluru), `/` 200.

## Honest limitations

- **Ephemeral DB** — sessions/jobs/audit reset per cold start.
- **Cold-start latency** — ~4s model load on first hit after idle.
- **Serverless concurrency** — `sync` workers=1 request at a time per instance; bulk 5k rows ~8.7s may hit `timeout=60`/platform limits under load.
- **No CDN offload for static** — `vercel.json` routes everything to `wsgi.py`.
- **Docs already say:** "Vercel production deploy not performed; serverless documented as non-preferred for this workload" (`KNOWN_LIMITATIONS.md`).
