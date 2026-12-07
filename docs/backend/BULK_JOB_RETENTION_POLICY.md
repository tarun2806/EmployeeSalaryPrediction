# Bulk Job Retention Policy

## Lifecycle

1. `POST /api/bulk/process` (or `/api/bulk_predict`, India variant) parses the
   upload **in memory** — the raw spreadsheet is never persisted.
2. Per-row results + errors + summary are serialized to JSON and stored on a
   `bulk_jobs` row with `token_hash` (SHA-256 of a `secrets.token_urlsafe(24)`
   capability token) and `expires_at = now + ESPS_BULK_JOB_TTL_MINUTES`
   (default **30 minutes**).
3. The raw token is returned once; only its hash is stored. Retrieval,
   scenario, export, and DELETE all resolve through `_get_temp_job(token)` —
   uniform 404 for unknown/expired/non-ephemeral jobs.
4. `DELETE /api/bulk/jobs/<token>` revokes access immediately (row deleted).

## Cleanup

`run_cleanup()` — bounded, idempotent, never raises:

| Table | Predicate | Batch cap (env) |
|---|---|---|
| `bulk_jobs` | `expires_at < now` | `ESPS_CLEANUP_JOB_BATCH` = 500/run |
| `sessions` | `expires_at < now` OR idle > 2× idle timeout | `ESPS_CLEANUP_SESSION_BATCH` = 500 |
| `rate_limits` | `window_end < now − ESPS_RATE_RETENTION_SECONDS` (1h) | `ESPS_CLEANUP_RATE_BATCH` = 1000 |
| `audit_events` | `timestamp < now − ESPS_AUDIT_RETENTION_DAYS` (only if >0) | 1000 |

Deletes use `WHERE pk IN (SELECT pk … LIMIT n)` — portable SQLite/PostgreSQL,
bounded work per run, concurrency-safe (single DELETE statement per table).

**Triggers**: (a) scheduled `python -m app sweep` (authoritative — see
PRODUCTION_CONFIGURATION.md for cron examples); (b) opportunistic
`_maybe_sweep_jobs()` throttled to once/60s on API traffic as a safety net;
(c) per-request expiry check in `_get_temp_job` (expired tokens 404 even if
the row still exists).

## Retention answers

- **Employee-level results**: deleted at TTL expiry (≤30 min default), or
  earlier on user DELETE. Never retained indefinitely.
- **Job metadata**: same row — gone with results.
- **Uploads**: never written to disk/DB.
- **Tokens**: raw token never stored or logged (path redaction in access
  logs; hash-only at rest).
- **Logs**: job creation logs id + aggregate summary only; row-level
  employee data is never logged.

## Monitoring

`run_cleanup()` returns per-table counts; totals feed the
`db_cleanup_deleted` metric (visible via `/api/admin/metrics`). Cleanup
failures are logged (`log.exception`) without sensitive data and never
propagate to requests.
