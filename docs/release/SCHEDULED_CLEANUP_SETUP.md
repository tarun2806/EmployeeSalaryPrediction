# Scheduled Cleanup Setup

The app provides a bounded, idempotent cleanup:

```bash
python -m app sweep        # prints JSON counts; never prints secrets
```

It deletes expired ephemeral `bulk_jobs`, stale `sessions`, and aged
`rate_limits` rows — bounded per-table batches
(`ESPS_CLEANUP_JOB_BATCH`, `ESPS_CLEANUP_SESSION_BATCH`,
`ESPS_CLEANUP_RATE_BATCH`, default 500/500/1000). Safe to run concurrently
with traffic; overlapping runs are harmless (each batch is a conditional
DELETE).

API traffic also triggers a throttled opportunistic sweep, so the scheduler
is a backstop, not a hard requirement — but production should still run it
on a schedule so expired jobs don't accumulate between visits.

## Recommended schedules

| Platform | Mechanism | Example |
|---|---|---|
| systemd host | timer unit | `OnCalendar=*:0/15` → `python -m app sweep` with `EnvironmentFile` |
| Docker/compose | sidecar or host cron | same command, `--env-file` prod env |
| Managed PG host | cloud scheduler → run job container/SSH | every 15 min |
| Vercel Cron | NOT recommended for `sweep` (needs the Flask process); if used, a protected HTTP endpoint would be required — none exists by design | — |

Cron example (every 15 min, prod env loaded from a 0600 file):

```cron
*/15 * * * * cd /opt/esps && set -a && . /etc/esps/env && set +a && \
  /opt/esps/.venv/bin/python -m app sweep >> /var/log/esps-sweep.log 2>&1
```

## Operational requirements

- **Production DB**: the command must run with `ESPS_DATABASE_URL` (or
  `ESPS_DB_PATH` for SQLite dev) pointing at the production database —
  same env file as the app.
- **No secrets in output**: `sweep` prints only JSON counts; env file stays
  out of logs (`set -a; . env` doesn't echo).
- **Failure observability**: non-zero exit or missing log heartbeat should
  alert (see MONITORING_AND_ALERTING.md). Sweep never raises inside the app;
  the CLI propagates exceptions → cron mails/logs them.
- **Overlap safety**: verified — bounded DELETEs are idempotent; a second
  concurrent run simply deletes fewer rows.
- **Bounded work**: each run deletes at most `batch` rows per table; large
  backlogs drain over successive runs rather than one long transaction.

## Verification

```bash
# seed an expired job, run sweep, confirm deletion + JSON output
python -m app sweep
# expect e.g. {"bulk_jobs_deleted": N, "sessions_deleted": N, "rate_limits_deleted": N}
```

Tests covering this: `tests/test_backend.py` cleanup cases and
`e2e/pg_compat.py` "cleanup removes expired rows" (PostgreSQL-verified).
