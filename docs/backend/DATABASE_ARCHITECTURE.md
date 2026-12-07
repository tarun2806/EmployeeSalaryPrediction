# Database Architecture

## Engines

| Environment | Engine | Configuration |
|---|---|---|
| Development | SQLite (file) | `ESPS_DB_PATH` or default `./history.db`; `connect_args.timeout=30` |
| Testing | SQLite (temp file per test) | `ESPS_DB_PATH` → pytest `tmp_path`; isolated per test |
| Production | **PostgreSQL** | `ESPS_DATABASE_URL=postgresql+psycopg://…` (+`sslmode=require` for TLS) |

URL resolution order (`app.db_models.database_uri()`):
`ESPS_DATABASE_URL` → `ESPS_DB_PATH` (as `sqlite:///path` unless it already
has a scheme) → `/tmp/history.db` on Vercel → `./history.db`.
PostgreSQL/MySQL URLs pass through unchanged. `psycopg[binary]==3.2.13` is in
`requirements.txt` for the production driver.

## Schema (8 tables)

`organizations`, `users`, `organization_memberships`, `sessions`,
`audit_events`, `history` (legacy, retained for compatibility),
`rate_limits`, `bulk_jobs` — plus `alembic_version`.

All timestamps are `DateTime(timezone=True)` written as UTC via
`app.db_models.utcnow()`; `as_utc()` normalizes naive reads (SQLite returns naive
even for tz-aware columns — verified experimentally).

## Connection management

- **PostgreSQL**: `pool_size=5`, `max_overflow=10`, `pool_timeout=10s`,
  `pool_recycle=1800s`, `pool_pre_ping=True` (health-checks connections out
  of the pool). Tunable via `ESPS_DB_POOL_*`.
- **SQLite**: SQLAlchemy default pooling (SingletonThreadPool per thread);
  WAL is NOT enabled by default — SQLite's single-writer lock is the real
  constraint; the app's write volume (sessions, audit, rate counters, job
  rows) is small. `timeout=30` avoids spurious `database is locked` under
  brief write contention.
- Sessions: Flask-SQLAlchemy scoped session; `db.session` is removed at
  app-context teardown automatically. Raw `db.engine.begin()` blocks are
  used for rate limiting/cleanup — always committed or rolled back, never
  leaked (verified: no `Session` reuse across requests).

## Persistence decisions

| Data | Persisted? | Retention |
|---|---|---|
| Admin users / memberships | Yes (required for auth) | Indefinite |
| Sessions | Yes (server-side) | TTL 12h + idle 120min; expired rows deleted by cleanup |
| Audit events | Yes | Indefinite by default; `ESPS_AUDIT_RETENTION_DAYS` optional |
| Rate-limit counters | Yes (bounded) | Windows deleted after `ESPS_RATE_RETENTION_SECONDS` (1h) |
| Bulk jobs (results JSON) | Yes, **ephemeral** | `ESPS_BULK_JOB_TTL_MINUTES` (30min) then deleted |
| Uploaded spreadsheets | **No** — parsed to DataFrame in memory, never stored | n/a |
| Prediction history | No server-side storage (Phase 1: browser IndexedDB only) | n/a |

## Portability rules followed

- No vendor-specific SQL in app code; cleanup uses `DELETE … WHERE pk IN
  (SELECT … LIMIT n)` which works on both SQLite and PostgreSQL.
- Rate-limit upsert `INSERT … ON CONFLICT(key) DO NOTHING` works on both
  (SQLite ≥3.24, PostgreSQL).
- `ON CONFLICT`/`ILIKE`/JSONB etc. are NOT used.
- Migrations are dialect-aware: 0002 alters column types only on PostgreSQL.
