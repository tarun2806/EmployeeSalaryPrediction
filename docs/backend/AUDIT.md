# Phase 4 Backend Audit

Scope: `app/main.py`, `db_models.py` (new), `migrations/`, `alembic.ini`,
`scripts`/CLI, `vercel.json`, `.env.example`, `requirements.txt`, all tests.

## Baseline findings → resolutions

| # | Finding | Resolution |
|---|---------|------------|
| 1 | No migration system — `db.create_all()` + ad-hoc `_migrate_schema` column adds at boot | Alembic introduced: `alembic.ini`, `migrations/env.py`, baseline `9383594ef845`, `0002_tz_aware`. Legacy DBs stamped at baseline then upgraded; fresh DBs fully migrated. |
| 2 | `datetime.utcnow()` deprecated throughout models + app code | `db_models.utcnow()` (aware UTC) everywhere; columns are `DateTime(timezone=True)`; `as_utc()` normalizes legacy naive reads; PG `timestamptz` conversion in migration 0002. |
| 3 | Opportunistic-only job cleanup; `_get_temp_job` ran a full expired-job DELETE on **every token lookup** | Bounded `run_cleanup()` (IN-subquery LIMIT deletes, works on SQLite+PG); throttled `_maybe_sweep_jobs` for opportunistic runs; authoritative path = `python -m app sweep` for schedulers. |
| 4 | `rate_limits.window` stored a window *index* whose meaning depended on each limiter's `window_seconds` — stale rows couldn't be identified uniformly | Window now stores the window's **end epoch**; cleanup deletes `window < now − retention`. Atomic upsert+conditional UPDATE retained (verified under 20-thread test: exactly 5/20 allowed at limit 5). |
| 5 | No connection-pool config; SQLite and PostgreSQL treated identically | `engine_options()`: PG gets pool_size=5, max_overflow=10, pool_timeout=10s, pool_recycle=1800s, pool_pre_ping; SQLite gets `connect_args.timeout=30`. All env-tunable. |
| 6 | No structured logs; access log absent; bulk tokens could leak into logs | `_JsonFormatter` (`ESPS_LOG_FORMAT=json`); per-request access log with method/path/status/duration_ms/request_id/client_ip; `/api/bulk/jobs/<token>` path segment redacted. |
| 7 | `/api/health` conflated liveness and readiness | `/api/health` unchanged (compat); new `/api/ready` returns `{database, schema, model_artifacts}` booleans, 200/503; `/api/admin/metrics` (HR_ADMIN+) exposes aggregate counters only. |
| 8 | No startup config validation | `_validate_config()`: production requires `ESPS_SECRET_KEY` (RuntimeError otherwise), warns on ephemeral SQLite/non-PG DB; invalid numeric env vars fail fast. |
| 9 | Legacy users table could lack current columns (`is_active`, `last_login_at`) — `create_all` never alters | `_ensure_model_columns()` adds missing columns (nullable, correct compiled types, unique indexes) + backfills `is_active=1`. Covered by test. |
| 10 | `preprocess.json`-era models load lazily on first predict → cold-start latency | Unchanged (intentional); `/api/ready` uses `load_all()` so readiness implies models actually load. |

## What was verified already-correct (kept)

- Capability-token bulk jobs: only SHA-256 hashes stored, `secrets.token_urlsafe(24)`, uniform 404 for unknown/expired, TTL enforced, DELETE revokes, scenario/export share `_get_temp_job`.
- Upload hardening: 5MB cap, magic bytes, zip-bomb guard, row/col/cell limits, 5000-row cap.
- Bulk concurrency: `BULK_SEM` bounded semaphore → 503 BUSY rather than unbounded queue.
- Rate limiter: atomic upsert + conditional update; fails closed on DB error.
- CSRF on admin surfaces; session token hashes only; audit events append-only with no PII.
- `_safe_cell` formula-injection guard on exports.

## Performance measured (local dev, legacy model)

- `/api/predict`: p50 ≈ 18 ms warm (first call ≈ 3.7 s — SHAP explainer init, one-time).
- `/api/bulk/process` 5,000 rows: ≈ 8.7 s synchronous.
- XLSX export of a 5,000-row job: ≈ 1.3 s, ~256 KB.
- See REQUEST_TIMEOUT_CONFIGURATION.md for deployment limits vs these numbers.
