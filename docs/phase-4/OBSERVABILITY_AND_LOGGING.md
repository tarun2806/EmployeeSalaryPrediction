# Observability & Logging

## Structured logging

`ESPS_LOG_FORMAT=json` switches the root handler to `_JsonFormatter` — one
JSON object per line: `ts, level, logger, msg` + structured extras
(`request_id, method, path, status, duration_ms, client_ip, error`).
Default remains human-readable text for development.

## Access log

Every `/api/*` request emits one line after the response:
`METHOD sanitized_path -> STATUS (duration_ms) rid=… ip=…`.

**Sanitization**: `/api/bulk/jobs/<token>` and sub-paths are rewritten to
`/api/bulk/jobs/<redacted>` before logging — capability tokens never reach
logs. Static/page requests are not access-logged (noise).

## What is never logged

Passwords, session tokens, CSRF tokens, raw bulk-job tokens, uploaded file
contents, employee names/salaries, DB URLs/credentials, secret keys.
`audit()` stores only action + bounded JSON detail (callers pass ids/roles,
never secrets). Verified by `test_access_log_redacts_bulk_token` and the
Phase 1/2 security tests.

## Metrics (in-process, `/api/admin/metrics`, HR_ADMIN+)

| Counter | Source |
|---|---|
| `requests` | every request (after_request) |
| `errors_5xx` | status ≥ 500 |
| `rate_limited` | status 429 |
| `bulk_jobs_created` | both bulk job creation paths |
| `db_cleanup_deleted` | rows removed by `run_cleanup` |
| `uptime_seconds`, `database_dialect`, `bulk_jobs_ttl_minutes`, `bulk_concurrency` | snapshot fields |

In-process counters reset on restart — they are operational signals, not a
metrics pipeline. No external monitoring (Datadog/etc.) is configured or
claimed.

## Health vs readiness vs metrics

- `/api/health` — minimal liveness-style probe `{status, models_loaded,
  db_ok}` (shape frozen by existing tests).
- `/api/ready` — dependency readiness `{database, schema, model_artifacts}`,
  200/503. Runs `SELECT 1`, checks `alembic_version` exists, and calls
  `load_all()` (cached after first load — cheap on repeat).
- `/api/admin/metrics` — authenticated aggregate counters.

## Suggested production log queries

- 5xx rate: `level=ERROR` or `status>=500` in access lines.
- Abuse: `status=429` grouped by `client_ip`.
- Bulk load: `bulk_jobs_created` delta + `duration_ms` on
  `/api/bulk/process` lines.
- Cleanup: `DB cleanup removed rows:` info lines / `db_cleanup_deleted`.
