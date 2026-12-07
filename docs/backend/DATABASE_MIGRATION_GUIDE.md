# Database Migration Guide

## System

Alembic 1.16.4. `alembic.ini` + `migrations/env.py` (imports `app.db_models`
only — never `app/main.py` — so migrations run without the Flask app).
The DB URL comes from `app.db_models.database_uri()` at runtime.

Revisions:

| Revision | Content |
|---|---|
| `9383594ef845` (baseline) | All 8 tables + indexes, `DateTime(timezone=True)` columns, unique `bulk_jobs.token_hash` index, `rate_limits.window` index |
| `0002_tz_aware` | PostgreSQL-only: converts timestamp columns to `TIMESTAMP WITH TIME ZONE` (`AT TIME ZONE 'UTC'`); no-op on SQLite |

## How schema is applied at startup

`create_app()` → `_ensure_schema()` inside an app context:

1. `alembic_version` table present → `alembic upgrade head`.
2. Tables exist but no `alembic_version` (pre-Alembic DB) →
   `db.create_all()` (missing tables only) → `_ensure_model_columns()`
   (adds missing columns to existing tables, backfills `users.is_active`)
   → `_migrate_schema()` (legacy tenancy backfill) → `stamp 9383594ef845`
   → `upgrade head` (runs 0002 on PostgreSQL).
3. Empty DB → `upgrade head` (0001 + 0002).

## CLI

```bash
# Apply pending migrations to the configured database
ESPS_DATABASE_URL=... .venv/bin/python -m alembic upgrade head

# View current revision
.venv/bin/python -m alembic current

# Generate a new migration after model changes
.venv/bin/python -m alembic revision --autogenerate -m "describe change"

# One-shot bounded cleanup (schedule externally)
python -m app sweep
```

## Testing performed

- **Empty DB**: fresh `create_app` → `alembic_version = 0002_tz_aware`, all
  tables/indexes present (`test_fresh_db_runs_alembic_migrations`).
- **Pre-Alembic dev schema**: simulated old `users(role)` + column-poor
  `bulk_jobs` → columns added, `is_active` backfilled, legacy `ADMIN` role
  mapped to `SUPER_ADMIN` membership, rows preserved, stamped+upgraded
  (`test_legacy_db_migrates_preserving_data`).
- **Existing records**: audit/bulk rows survive repeated boots;
  second boot is a no-op (`test_migration_is_idempotent_on_second_boot`).
- **Head consistency**: post-boot `alembic_version` equals script head
  (`test_schema_is_alembic_head`).

## Rollback

`alembic downgrade -1` reverses 0002 (PG timestamptz → timestamp). Baseline
0001 downgrade drops all tables — **destructive; never run against data you
need**. No destructive migrations were introduced in Phase 4.

## Production notes

- Take a backup/snapshot before first `upgrade head` on an existing
  PostgreSQL database.
- Run migrations as a release step (`alembic upgrade head`) BEFORE rolling
  out new code that expects the new schema; the app also self-migrates at
  boot, so ordering is tolerant but explicit migration is preferred.
- `psycopg[binary]` must be installed for PostgreSQL URLs.
