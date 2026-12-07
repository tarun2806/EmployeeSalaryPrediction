# IP-05 — Database & SQL Questions (Q&A)

## ORM & schema

**Q: What ORM is used?**
Flask-SQLAlchemy 3.1 (`app/db_models.py`) over SQLAlchemy 2.x. `db = SQLAlchemy()`; `db.init_app(app)` in `create_app`.

**Q: What tables exist?**
8: `organizations`, `users`, `organization_memberships`, `sessions`, `audit_events`, `history` (dead), `rate_limits`, `bulk_jobs` — full columns in doc 09.

**Q: How are relationships modeled?**
Foreign keys (`user_id`, `organization_id`) + `organization_memberships` join table for many-to-many user↔org with role. `org_query()` enforces tenant scope at query level.

**Q: What are the key constraints?**
`users.username` unique+index, `sessions.token_hash` PK, `bulk_jobs.token_hash` unique+index, `organizations.name` unique, `rate_limits.key` PK, indexes on `sessions.expires_at`, `audit_events.timestamp/action/organization_id`, `bulk_jobs.created_at/expires_at/organization_id`.

## Migrations

**Q: How are migrations managed?**
Alembic. `alembic.ini` → `script_location = migrations`; `env.py` imports `app.db_models` only (not `app.main`) so migrations run without Flask. Head = `0003_window_end`.

**Q: What do the migrations do?**
`9383594ef845` baseline schema → `0002_tz_aware_timestamps` (timestamptz on PG) → `0003_window_end` (rename `rate_limits.window`→`window_end`).

**Q: How are legacy/pre-Alembic databases handled?**
`schema._migrate_schema` — detects old schema, stamps baseline, runs `COLUMN_RENAMES` backfills, `_migrate_legacy_users` into default org, `_seed_admin`. Verified by `pg_compat` "legacy DB stamped + upgraded" checks.

## Dialects & deployment

**Q: SQLite vs PostgreSQL — how supported?**
`database_uri()`: `ESPS_DATABASE_URL` (postgres/mysql/sqlite URI) > `ESPS_DB_PATH` > `VERCEL`→`/tmp/history.db` > repo `history.db`. `is_postgres()` branches dialect DDL (timestamptz). `psycopg[binary]` driver for PG.

**Q: Why does data disappear on Vercel?**
`VERCEL` env → `/tmp/history.db`; `/tmp` is ephemeral serverless storage wiped per cold start/redeploy. Sessions/jobs/audit lost. Demo-acceptable; `ESPS_DATABASE_URL`→Postgres fixes it with zero code change.

**Q: What breaks if DB is unavailable?**
`create_app` → `_ensure_schema` fails → app won't boot (fail-fast). `/api/ready` reports `database:false`. Routes that need DB return 500/503.

**Q: How is the DB connection pooled?**
`engine_options()` — `ESPS_DB_POOL_SIZE/OVERFLOW/RECYCLE/TIMEOUT`; `pool_pre_ping=True` (verified pg_compat) so stale connections are recycled.

## Queries & security

**Q: How is SQL injection prevented?**
ORM parameterization everywhere; `text()` used only in `_bounded_delete` with bound params. No string-interpolated SQL.

**Q: How does multi-tenancy work at the DB level?**
`organization_id` columns + `org_query(Model)` injects `organization_id == session.org_id`; `get_org_resource` checks per-record. Memberships in `organization_memberships`.

**Q: How are sessions stored?**
`sessions` table — `token_hash` (sha256 of cookie token, raw never stored), `user_id`, `organization_id`, `csrf_token`, `expires_at`, `last_seen_at`, `ip`, `user_agent`.

**Q: What data is server vs browser?**
Server: users/orgs/members/sessions/audit/bulk_jobs/rate_limits. Browser-only: anonymous prediction history in IndexedDB (`history.js`) — never touches server.

**Q: What is the `history` table for?**
`PredictionHistory` — schema exists, **no route reads/writes it** (verified dead table kept for compatibility). Honest answer if asked.

**Q: How is cleanup done?**
`maintenance.run_cleanup` + `_sweep_expired_jobs`: `_bounded_delete` in batches (`ESPS_CLEANUP_*_BATCH`) removes expired sessions/rate_limits/bulk_jobs/audit_events. CLI: `python -m app sweep`.
