# Monitoring & Alerting

## Available signals (no external vendor required to start)

| Endpoint | Auth | Contents |
|---|---|---|
| `GET /api/health` | public | liveness — process + core deps |
| `GET /api/ready` | public | readiness — DB reachable, migrations at head, model artifacts load |
| `GET /api/admin/metrics` | SUPER_ADMIN | in-process counters: requests, errors_5xx, rate_limited, bulk_jobs_created, db_cleanup_deleted, uptime, pool/dialect info |
| App logs | — | `ESPS_LOG_FORMAT=json` for aggregation; request IDs on errors |

## Important caveat — in-process metrics

`_METRICS` counters **reset on every restart/deploy** and are per-worker
(N gunicorn workers ⇒ N independent counters; `/api/admin/metrics` shows
only the worker that served the request). Treat them as smoke signals, not
billing-grade telemetry. For production:

- **Recommended**: scrape `/api/ready` + `/api/health` from the LB/uptime
  checker (UptimeRobot/BetterStack/Cloudflare health checks — free tiers).
- **Recommended**: ship JSON logs to any log drain (host journald, Docker
  logs → Loki/Datadog/etc. — choose per platform; none mandated here).
- **Optional later**: Prometheus `/metrics` endpoint — not implemented;
  would be a small additive change if adopted.

## Suggested alert conditions

| Condition | Source | Severity |
|---|---|---|
| `/api/ready` non-200 for 2+ min | uptime checker | page |
| 5xx rate > 1% over 5 min | logs / LB metrics | warn→page |
| 429 rate spike (>10× baseline) | logs (`rate_limited` counter, log lines) | warn (possible abuse or legit bulk user) |
| `MODELS_UNAVAILABLE` in logs | app logs | page (artifact/manifest failure) |
| bulk job p95 > 30 s | logs/timing | warn (capacity) |
| cleanup `sweep` non-zero exit or stale log heartbeat | cron monitoring | warn |
| DB connection errors / pool timeouts | logs (`pool_pre_ping` failures, SQLAlchemy errors) | page |
| disk > 80% on DB/log volumes | host metrics | warn |
| cert expiry < 14 days | LB/CF | warn |

## Log fields worth alerting on (already emitted)

- `request_id` on error responses — correlate client report ↔ logs.
- `MODELS_UNAVAILABLE`, `checksum mismatch`, `signature invalid` —
  integrity gate tripped.
- `BUSY` 503s — bulk concurrency saturated (`ESPS_BULK_CONCURRENCY`).
- Rate-limit DB errors — limiter fails closed, so spikes = DB trouble.

## What is NOT monitored (honest gaps)

- No APM/tracing; no per-endpoint latency histogram persisted.
- No alerting is currently **active** — this document is the plan; wiring
  it to a real monitor is an external setup step.
- Browser-side errors are only visible via Playwright CI, not production
  RUM (no analytics added by design).
