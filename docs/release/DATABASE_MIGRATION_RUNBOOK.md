# Database Migration Runbook

Revisions: `9383594ef845` (baseline) → `0002_tz_aware` → `0003_window_end` (head).
All migrations are **additive or rename-only**; no destructive operations.

## Pre-flight

1. **Backup first** — see BACKUP_AND_DISASTER_RECOVERY.md. Do not skip.
2. Record current revision:
   `psql $DATABASE_URL -c "SELECT version_num FROM alembic_version;"`
   (SQLite: `sqlite3 history.db "SELECT version_num FROM alembic_version;"`)
3. Deploy the new code to a staging slot or keep old workers running —
   migrations must be backward-compatible with the previous release
   (true here: only additive columns + one column rename handled in code).
4. Confirm no other operator is mid-migration.

## Migration procedure (controlled release step)

```bash
# 1. Backup (provider snapshot or pg_dump — verified restorable)
# 2. Check current head
alembic current            # or: flask db current equivalent via app context
# 3. Apply migrations ONCE, from a single shell with prod env loaded
ESPS_ENV=production ESPS_DATABASE_URL=... alembic upgrade head
# 4. Verify
alembic current            # expect 0003_window_end
psql ... -c "\d rate_limits"   # window_end column present, no 'window'
alembic check              # model vs DB drift (if configured)
# 5. Readiness
curl -fsS https://<host>/api/ready
# 6. Roll app release (gunicorn restart / platform deploy)
# 7. Smoke: /api/health, /api/model, one anonymous /api/predict, admin login
```

**Do not** let N app instances race migrations: the app runs
`alembic upgrade head` at startup inside `create_app`, which is safe for
these additive revisions, but the runbook path (explicit `alembic upgrade
head` before rollout) is preferred for production so schema state is known
before traffic shifts.

## Rollback

- Migrations are additive → app rollback is normally "deploy previous
  release"; old code tolerates extra columns.
- `rate_limits.window`→`window_end` rename: old code expecting `window`
  would break — **roll forward preferred**; if forced, restore DB backup
  taken pre-migration rather than downgrading Alembic (no `downgrade()`
  path is exercised in tests; test it on staging before relying on it).
- Worst case: restore the verified backup (RTO per BACKUP_AND_DISASTER_RECOVERY.md).

## Fresh install

Empty DB → `alembic upgrade head` creates full schema; first boot seeds the
admin only if `ESPS_ENV != production` OR explicit `ADMIN_*`/`ESPS_ADMIN_*`
credentials are set — production refuses generated passwords (fail closed).

## SQLite note

Dev/test only. `ESPS_DB_PATH` + `alembic upgrade head` works identically;
`history.db` in repo root is a local dev artifact and gitignored.
