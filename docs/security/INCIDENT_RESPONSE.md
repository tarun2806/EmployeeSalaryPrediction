# Incident Response Guide

## Detection sources

| Signal | Where |
|---|---|
| Rate-limit rejections | App logs: `Rate limited: ip=… path=… code=…` |
| Login abuse | Logs: `Failed login`, `Login locked out`; `audit_events` (`login_failed`, `login_locked`) |
| Upload abuse | Logs: `Upload rejected` (oversize/unparseable), 413/415/422 spikes |
| Bulk-job probing | 404 spikes on `/api/bulk/jobs/*` in access logs |
| Server errors | `Prediction failed`, `Bulk row … failed`, health `status != ok` |
| Edge events | Cloudflare Security → Events (once configured) |
| DB pressure | `rate_limits` table growth; `bulk_jobs` rows near TTL |

## Triage queries (SQLite)

```sql
-- top rate-limited keys right now
SELECT key, SUM(count) c FROM rate_limits GROUP BY key ORDER BY c DESC LIMIT 20;
-- recent admin/auth audit events
SELECT timestamp, username, action, ip FROM audit_events
  ORDER BY id DESC LIMIT 50;
-- bulk jobs currently alive
SELECT id, filename, total_rows, created_at, expires_at FROM bulk_jobs;
```

Log queries (stdout/stderr aggregation):

```bash
grep "Rate limited" app.log | tail -100
grep -E "Failed login|locked out" app.log | tail -50
grep "Upload rejected" app.log | tail -50
```

## Response playbook

### Suspected abuse of public endpoints
1. Identify source IPs/ASNs from `Rate limited` logs or Cloudflare events.
2. Confirm app is healthy: `GET /api/health`.
3. If volumetric: enable Cloudflare "Under Attack" mode temporarily **only on
   `/api/*`** via a WAF custom rule with JS challenge — never site-wide.
4. If a single IP: block at Cloudflare (IP Access Rules) or, without CF, ask
   the host to null-route; the app-level per-IP limit already caps them at
   300 req/min.
5. If many IPs (botnet): raise `API_RATE_LIMIT`? **No** — instead tighten
   Cloudflare rate rules; app limits are per-IP by design.

### Suspected bulk-upload attack (zip bombs, parser floods)
1. Check `Upload rejected` logs for pattern (all one IP? all `.xlsx`?).
2. Temporarily lower limits via env if needed:
   `ESPS_BULK_CONCURRENCY=1`, restart. There is no env for row/size caps —
   they are code constants; a deploy is required to change them.
3. Block the path at Cloudflare: WAF custom rule `(http.request.uri.path contains "/api/bulk/") → Block`.

### Suspected admin compromise
1. `SELECT * FROM audit_events ORDER BY id DESC` — review `login`,
   `member_*`, `password_change`, `org_create`.
2. Revoke sessions: `DELETE FROM sessions;` (forces re-login everywhere).
3. Rotate `ADMIN_PASSWORD`/`ESPS_SECRET_KEY` env vars and redeploy.
4. Check `users`/`organization_memberships` for unexpected rows.

### Suspected data exposure
1. Bulk jobs self-expire (30 min) — no action needed for job data.
2. Check whether any export was fetched: `audit_events.action='export'`.
3. If model artifacts were tampered: `load_all()` fails closed via
   `models/SHA256SUMS`; restore artifacts from git and investigate access.

## What is safe by design (don't over-react)

- 404s on `/api/bulk/jobs/<random>` are expected probing noise, not a breach.
- Bulk job tokens in URLs are bearer capabilities; they expire and cannot be
  enumerated.
- Browser-local history is unreachable by the server — a "history leak" report
  is almost certainly client-side only.

## Contacts / escalation

- App owner: repository maintainer.
- Hosting: Vercel support; edge: Cloudflare support (once configured).
- Secrets rotation authority: whoever owns the deployment env vars.
