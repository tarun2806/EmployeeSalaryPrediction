# PostgreSQL Production Setup

## Connection

`ESPS_DATABASE_URL=postgresql+psycopg://user:pass@host:5432/esps?sslmode=require`

- **TLS required in production**: `sslmode=require` (or `verify-full` with a
  pinned CA). The app does not strip query params — pass them in the URL.
- Driver: `psycopg[binary]==3.2.13` (psycopg 3, binary wheel — already in
  `requirements.txt`).
- SQLite remains the dev/test default via `ESPS_DB_PATH`; no code path
  requires PostgreSQL features beyond what Alembic migrations handle.

## Pooling (SQLAlchemy engine config in `create_app`)

| Env | Default | Meaning |
|---|---|---|
| `ESPS_DB_POOL_SIZE` | 5 | persistent connections per process |
| `ESPS_DB_MAX_OVERFLOW` | 10 | burst connections above pool_size |
| `ESPS_DB_POOL_TIMEOUT` | 10 s | wait for a connection |
| `ESPS_DB_POOL_RECYCLE` | 1800 s | recycle connections (LB/NAT idle timeouts) |

`pool_pre_ping` is enabled — stale connections are detected before use.
With gunicorn `preload_app`, each forked worker gets its own engine/pool;
total connections ≈ workers × (pool_size + overflow). Size the PG
`max_connections` accordingly (3 workers × 15 = 45 + admin headroom).

## Server-side recommendations

- `shared_buffers` ~25% RAM, `work_mem` modest (queries are small OLTP).
- Enable `pg_stat_statements` for query observability.
- Point-in-time recovery (WAL archiving or provider PITR) — see
  BACKUP_AND_DISASTER_RECOVERY.md.
- Run migrations from a **single controlled step**, never from every app
  instance on boot racing each other — the app stamps/upgrades at startup,
  which is safe for additive migrations but the release procedure below is
  the authoritative path.

## Verified locally (real PostgreSQL 16, docker)

`e2e/pg_compat.py` — **14/14 pass**:

- fresh `alembic upgrade head` on empty DB
- all tables incl. `organizations`, `users`, `sessions`, `audit_events`,
  `bulk_jobs`, `rate_limits`, `alembic_version`
- `timestamptz` columns on PG (migration `0002_tz_aware`)
- `rate_limits.window_end` naming (migration `0003_window_end`; `window` is
  a reserved word in PG — this was a real bug found by this harness)
- pool pre-ping + size config present
- `/api/health`, `/api/ready`, `/api/model` OK on PG
- atomic fixed-window rate limiting under 20-thread contention (5 allowed
  of 20 limit — no overshoot)
- bounded cleanup removes expired rows only
- unique constraint enforced + transaction rollback verified
- legacy-schema DB stamped and upgraded to head with data preserved
  (legacy users→org memberships, bulk_jobs token columns backfilled,
  rate_limits rows migrated)

## Not verified (requires real infra)

- Managed-PG specifics (RDS/Cloud SQL/Neon) — TLS modes, failover,
  connection limits differ per provider.
- Multi-instance concurrent migration safety under real deploy automation.
- Production backup/restore — procedure documented, provider config pending.
