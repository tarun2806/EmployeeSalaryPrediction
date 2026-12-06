# Rate Limiting Architecture

## Design

DB-backed **fixed-window** counters in `rate_limits(key PK, window, count)`.

- `window` now stores the window's **end epoch** (`(t // w + 1) * w`), so a
  row's staleness is self-describing regardless of which limiter created it
  (60s API/predict/bulk windows, 300s login-lockout windows).
- `rate_allow(key, limit, window_seconds)`:
  `INSERT … ON CONFLICT(key) DO NOTHING` then
  `UPDATE … SET count = count + 1 WHERE key = :k AND count < :lim`.
  The conditional UPDATE makes the check-and-increment atomic — parallel
  requests cannot overshoot (verified: 20 threads, limit 5 → exactly 5
  allowed, `test_rate_limit_atomic_under_threads`).
- Fails **closed** on DB errors (returns False → 429) — a DB outage cannot
  become a rate-limit bypass.
- `rate_peek` reads without consuming (login lockout check);
  `rate_reset_prefix` clears a subject's counters after successful login.

## Limits in force

| Scope | Key | Limit | Window |
|---|---|---|---|
| All `/api/*` | `api:{ip}` | 300 | 60s |
| `/api/predict` | `predict:{user|ip}` | 60 | 60s |
| `/api/bulk/process`, `/api/bulk_predict` | `bulkproc:`/`bulk:{user|ip}` | 20 | 60s |
| `/api/bulk/validate` | `bulkval:{user|ip}` | 60 | 60s |
| Scenario sim | `sim:{user|ip}` | 120 | 60s |
| Analytics | `analytics:{user|ip}` | 30 | 60s |
| Login failures | `loginfail:{ip}:{username}` | 5 | 300s |

Subject = `u<id>` for authenticated sessions, else client IP — shared NAT
users share an IP bucket (documented limitation; per-user limits apply once
logged in).

## Client IP / proxy trust

`_client_ip()` returns `request.remote_addr`. `X-Forwarded-For` is honored
**only** when `ProxyFix` is installed via `ESPS_TRUSTED_PROXY=1` — enable it
only behind a proxy you control (e.g. Cloudflare → Vercel), never for
direct-exposed deployments. Spoofed XFF cannot bypass limits otherwise.

## Storage bounds & cleanup

Expired windows are deleted by `run_cleanup()` (`window_end < now − 3600s`,
batch ≤1000/run). The old probabilistic `window % 50` prune was removed —
cleanup is now deterministic and bounded. With the limits above, steady-state
row count is small (one row per subject per window).

## Retry-After & responses

429 responses carry `Retry-After` (window remainder for lockouts, 60s
default) and code `RATE_LIMITED`/`LOCKED_OUT`; security log line includes ip
+ path + code, no PII.

## PostgreSQL concurrency

The upsert+conditional-UPDATE pattern is standard SQL executed inside
`engine.begin()` — row-level locking on Postgres makes it correct under
concurrency; pool settings (5+10) comfortably cover the request rate this
app serves. No Redis needed at this scale; revisit only if multi-instance
deployments make DB write volume a bottleneck (documented, not implemented).
