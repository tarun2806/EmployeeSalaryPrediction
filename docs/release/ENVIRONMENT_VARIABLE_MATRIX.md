# Environment Variable Matrix

Legend: **R**equired in prod · **O**ptional · **D**ev-only default ·
**E**nv-specific. Template: `.env.example` (no real values — copy and fill).

## Core

| Variable | Prod | Notes |
|---|---|---|
| `ESPS_ENV` | R | `production` enables strict checks (secret key required, no generated admin password, SQLite-in-/tmp refused) |
| `ESPS_SECRET_KEY` | R | Long random; signs sessions/CSRF. No default in prod — app refuses to boot without it |
| `ESPS_DATABASE_URL` | R (prod) | `postgresql+psycopg://…?sslmode=require`. Wins over `ESPS_DB_PATH` |
| `ESPS_DB_PATH` | D | SQLite path for dev/test (`./history.db`) |

## Admin seeding (first boot only, empty users table)

| Variable | Prod | Notes |
|---|---|---|
| `ESPS_ADMIN_USER` / `ADMIN_USERNAME` | R if seeding | Choose explicitly; never a generated password in prod |
| `ESPS_ADMIN_PASSWORD` / `ADMIN_PASSWORD` | R if seeding | Strong; stored hashed (werkzeug). Provide via secret manager |
| `ESPS_ADMIN_EMAIL` | O | Audit/notification address |
| `ESPS_DEFAULT_ORG_NAME` | O | Default org for seeded admin + migrated legacy rows |

## Sessions / cookies

| Variable | Default | Notes |
|---|---|---|
| `ESPS_SESSION_HOURS` | 12 | Absolute session lifetime |
| `ESPS_SESSION_IDLE_MINUTES` | 120 | Idle timeout |
| `ESPS_COOKIE_SECURE` | auto | `1` force Secure; `0` never; unset = HTTPS-only. Keep auto/1 in prod |
| `ESPS_TRUSTED_PROXY` | off | `1` installs ProxyFix(x_for=1) — ONLY behind exactly one trusted proxy hop; verify client IPs in logs |

## Database pool (PostgreSQL only)

| Variable | Default |
|---|---|
| `ESPS_DB_POOL_SIZE` | 5 |
| `ESPS_DB_MAX_OVERFLOW` | 10 |
| `ESPS_DB_POOL_TIMEOUT` | 10 (s) |
| `ESPS_DB_POOL_RECYCLE` | 1800 (s) |

## Rate limits / bulk / uploads

| Variable | Default | Notes |
|---|---|---|
| `ESPS_LOGIN_MAX_ATTEMPTS` | 5 | Brute-force lockout |
| `ESPS_LOGIN_LOCKOUT_SECONDS` | 300 | |
| `ESPS_BULK_JOB_TTL_MINUTES` | 30 | Ephemeral job retention |
| `ESPS_BULK_CONCURRENCY` | 4 | In-process bulk thread cap |
| `ESPS_CLEANUP_JOB_BATCH` / `_SESSION_BATCH` / `_RATE_BATCH` | 500/500/1000 | `python -m app sweep` bounds |
| `ESPS_RATE_RETENTION_SECONDS` | 3600 | rate_limits row retention |
| `ESPS_AUDIT_RETENTION_DAYS` | 0 | 0 = keep forever (opt-in pruning) |

Upload limits are code constants (`MAX_CONTENT_LENGTH=5MiB`,
`MAX_BULK_ROWS=5000`, XLSX 64 MiB uncompressed cap) — not env-configurable
deliberately (abuse surface).

## Model selection / integrity

| Variable | Notes |
|---|---|
| `ESPS_MODEL_VERSION` | `legacy` \| `v2-ibm` \| `india-salary` (registry `active` default) |
| signing | No env var — auto-detected: `models/SHA256SUMS.sig` + `models/release.pub` presence enables signature gate (fail closed). Private key NEVER deployed |

## Server / logging

| Variable | Default | Notes |
|---|---|---|
| `ESPS_GUNICORN_BIND` | `127.0.0.1:8000` | gunicorn.conf.py |
| `ESPS_GUNICORN_WORKERS` | 3 | size to RAM (~235 MB/worker observed) |
| `ESPS_GUNICORN_TIMEOUT` | 60 | > bulk 5k ≈ 9–12 s |
| `ESPS_GUNICORN_MAX_REQUESTS` | 500 | worker recycling |
| `ESPS_GUNICORN_LOG_LEVEL` | info | |
| `ESPS_LOG_FORMAT` | text | `json` for log aggregation |
| `ESPS_ALLOWED_ORIGINS` | localhost:5000,127.0.0.1:5000 | CORS — set to real origin(s) in prod |

## Validation rules

- No default production secrets anywhere; missing `ESPS_SECRET_KEY` in
  production = boot failure (verified by tests).
- No secrets in frontend JS (checked: zero `localStorage`/`sessionStorage`,
  tokens memory-only).
- `.env` gitignored; `.env.example` contains placeholders only.
- Docs contain no real credentials.
