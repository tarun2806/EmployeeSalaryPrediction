# Backup & Disaster Recovery

## What needs backup

| Asset | Method | Frequency (recommended) | Retention |
|---|---|---|---|
| PostgreSQL DB | provider PITR / `pg_dump -Fc` | continuous PITR + daily dump | 30 days |
| Model artifacts | git (tracked) + release bundle archive | per release | all releases |
| Env/secrets | secret manager export (encrypted) | on change | versioned |
| App code | git | per commit | full history |

**Not needed in backups**: bulk job rows are ephemeral by design (TTL);
prediction history lives in users' browsers (IndexedDB) — losing it is a
client-side event, not a server backup concern.

## PostgreSQL backup

- **Managed PG** (RDS/Cloud SQL/Neon): enable automated backups + PITR —
  provider feature, configure in account (pending external setup).
- **Self-hosted**: `pg_dump -Fc` nightly + WAL archiving for PITR:
  ```bash
  pg_dump "$DATABASE_URL" -Fc -f esps-$(date +%F).dump
  # verify immediately:
  pg_restore -l esps-$(date +%F).dump | head
  ```
- Encrypt dumps at rest (provider encryption or `age`/`gpg` before upload
  to object storage); restrict read access to DBAs/release engineers.

## Restore procedure

1. Provision empty PostgreSQL (same major version or newer).
2. Restore: `pg_restore -d "$DATABASE_URL" --no-owner esps-YYYY-MM-DD.dump`
   (or PITR to timestamp via provider console).
3. `alembic current` → confirm head `0003_window_end`; if restoring an older
   dump, `alembic upgrade head` (additive — safe).
4. Deploy the app version matching the dump era (model bundle compatible —
   see below).
5. `/api/ready` → 200; smoke predict + admin login.

## Model artifact restore (independent of DB)

Model bundle = `models/` tree **as a unit**: artifacts + `registry.json` +
`SHA256SUMS` (+ `SHA256SUMS.sig`/`release.pub` once signing is active).

- Rollback: check out the previous release tag/commit — `models/` is git-
  tracked, so `git checkout <prev> -- models/` restores a complete,
  manifest-consistent bundle. Never mix artifact versions across dirs.
- Verify after any restore: `python scripts/verify_artifacts.py models`.
- Retrain produces a NEW version directory + updated registry — rollback is
  flipping `registry.json.active`, but always ship manifest+signature for
  the exact tree being activated.

## Local restore exercise (performed)

SQLite dev equivalent verified during Phase 4/6 testing:

- created app DB → inserted org/user/session/bulk_job/audit rows →
  `cp history.db backup.db` → pointed `ESPS_DB_PATH` at the copy → app boot
  → all rows present, migrations idempotent. (pg_compat additionally
  verified legacy-DB upgrade preserving data on real PostgreSQL.)

A full `pg_dump`/`pg_restore` drill requires the production provider —
documented here, **not yet executed against real infra** (no production DB
exists yet).

## RPO / RTO targets (proposed)

- **RPO ≤ 5 min** with provider PITR; ≤ 24 h with daily dumps only.
- **RTO ≤ 1 h**: provision DB (~10 min) + restore (~15 min for expected
  size) + deploy + verify (~15 min) + buffer.
- Bulk jobs/sessions may be lost within their TTL — acceptable (ephemeral
  by design); audit_events retention is configurable
  (`ESPS_AUDIT_RETENTION_DAYS`) — set retention policy before enabling
  pruning in prod.

## Verification checklist (per restore drill)

- [ ] Row counts on key tables match pre-backup snapshot.
- [ ] `alembic current` = head.
- [ ] `/api/ready` green; anonymous predict works.
- [ ] Admin login works; audit_events chain intact.
- [ ] `verify_artifacts.py models` OK.
