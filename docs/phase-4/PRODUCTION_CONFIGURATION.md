# Production Configuration

## Required environment variables

| Variable | Required in prod? | Purpose |
|---|---|---|
| `ESPS_SECRET_KEY` | **Yes** — app refuses to boot without it (`RuntimeError`) | Session/token signing; random per-process key breaks multi-worker/restart sessions |
| `ESPS_DATABASE_URL` | **Strongly recommended** | PostgreSQL DSN, e.g. `postgresql+psycopg://user:pass@host:5432/esps?sslmode=require` |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | Yes (first boot) | Seed SUPER_ADMIN; prod refuses generated passwords |
| `ESPS_ENV=production` | Recommended | Enables prod checks (also auto-enabled when `VERCEL` set) |

## Recommended settings

```bash
ESPS_ENV=production
ESPS_SECRET_KEY=<long-random>
ESPS_DATABASE_URL=postgresql+psycopg://user:pass@host:5432/esps?sslmode=require
ESPS_TRUSTED_PROXY=1            # ONLY behind your own proxy (Cloudflare/Vercel)
ESPS_COOKIE_SECURE=1
ESPS_LOG_FORMAT=json
ESPS_BULK_JOB_TTL_MINUTES=30
ESPS_BULK_CONCURRENCY=4
# pool tuning if needed: ESPS_DB_POOL_SIZE=5 ESPS_DB_MAX_OVERFLOW=10 ...
```

## Startup validation (`_validate_config`)

- Production + missing `ESPS_SECRET_KEY` → **RuntimeError, no boot**.
- Production + SQLite-under-`/tmp` → ERROR log (ephemeral-state warning).
- Production + non-PostgreSQL scheme → WARNING.
- Non-numeric `ESPS_SESSION_HOURS`, `ESPS_BULK_JOB_TTL_MINUTES`,
  `ESPS_BULK_CONCURRENCY`, `ESPS_CLEANUP_JOB_BATCH` → **RuntimeError**.

## Scheduled cleanup

The app self-cleans opportunistically (throttled sweep on API traffic), but
the authoritative path is an external schedule — **no in-process scheduler
is used** (unsafe on serverless):

```cron
# every 5 minutes — adjust to your platform
*/5 * * * * cd /app && ESPS_DATABASE_URL=... python app.py sweep >> /var/log/esps-sweep.log 2>&1
```

- Vercel Cron: create a cron that invokes an authenticated sweep endpoint —
  **not implemented** (would need a protected route; documented as pending).
- The sweep is bounded (≤500 jobs/sessions, ≤1000 rate rows per run) and
  idempotent — overlapping runs are harmless.

## Deployment-specific notes

- **Vercel** (`vercel.json` present): `/tmp` SQLite is ephemeral — set
  `ESPS_DATABASE_URL` before real use; set function `maxDuration` ≥ 15s for
  bulk (measured 8.7s @ 5k rows); cron unsupported for sweep → rely on
  opportunistic sweep + short TTL.
- **gunicorn/systemd**: `gunicorn 'app:app' --workers 2 --timeout 60
  --bind 0.0.0.0:8000`; run `alembic upgrade head` (or let boot self-migrate)
  before traffic; schedule `python app.py sweep` via cron.
- **TLS for Postgres**: append `?sslmode=require` (or `verify-full` +
  `sslrootcert`) to `ESPS_DATABASE_URL`.
- **Cloudflare**: DNS/WAF configuration is explicitly out of scope this
  phase (carry-forward).

## Secrets hygiene

`.env` is gitignored; `.env.example` contains placeholders only. No real
credentials in repo, logs, or docs.
