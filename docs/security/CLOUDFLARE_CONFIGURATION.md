# Cloudflare Configuration (recommendations — NOT yet applied)

Status: **planned**. No DNS, Cloudflare, or Vercel settings have been changed.
Verify current state in the Cloudflare dashboard before applying anything.

## Architecture assumption

```
visitor → Cloudflare (proxy, orange cloud) → Vercel → Flask app (app/main.py)
```

If the app is served directly by Vercel without Cloudflare, sections marked
"edge-only" do not apply; the application-level controls in
SECURITY_ARCHITECTURE.md still hold.

## Required settings

1. **DNS**: proxy (orange-cloud) the apex/www records pointing at Vercel.
   Cloudflare for SaaS / CNAME setup per Vercel's Cloudflare guide. Do **not**
   change nameservers without a maintenance window.
2. **SSL/TLS**: mode **Full (strict)**; edge certs on, "Always Use HTTPS" on,
   minimum TLS 1.2, HSTS enable with `includeSubDomains` (app also emits HSTS
   on TLS responses).
3. **ProxyFix**: set `ESPS_TRUSTED_PROXY=1` in the Vercel/Flask environment
   **only if** Cloudflare (or another trusted LB) is actually in front and
   overwrites `X-Forwarded-For`. Cloudflare sends `CF-Connecting-IP` and a
   single trusted `X-Forwarded-For`; `ProxyFix(x_for=1)` consumes exactly one
   hop — correct for `client → CF → Vercel → Flask`.

## Recommended WAF / rules

Managed ruleset: enable **Cloudflare Managed Ruleset** (free tier OK) in
"block" for high-confidence signatures; keep the app-level validation as the
second layer — do not rely on WAF alone.

### Apply to all traffic

| Rule | Action | Why |
|---|---|---|
| Rate limit: >300 req/min per IP to `/api/*` | Block 10 min | Mirrors app `api:` bucket; edge stops abuse before it reaches Flask |
| Rate limit: >60 req/min per IP to `/api/predict` | Managed challenge → block | Predict is cheap but enumerable |
| Block requests with `Content-Length > 5 MiB` to `/api/bulk/*` | Block | App also enforces; edge saves bandwidth |
| Block non-GET/POST/OPTIONS methods on `/api/*` | Block | Surface reduction |
| Challenge (JS) only for repeated 4xx scanners | Managed challenge | Avoid challenging legitimate first-time users |

### Apply specifically to `/api/bulk/*` (highest risk)

| Rule | Action |
|---|---|
| Rate limit: >20 uploads/min per IP to `/api/bulk/process` and `/api/bulk_predict` | Block 10 min |
| Rate limit: >60/min to `/api/bulk/validate` | Block |
| Block uploads whose `Content-Type` is not `multipart/form-data` or `application/octet-stream` | Block |
| Block file extensions other than `.csv`/`.xlsx` in `filename=` param (edge can inspect multipart headers on Business+; otherwise rely on app checks) | Block where supported |
| Country restriction | **Do not enable** unless legally required — app is global/public |

### Bot / DDoS

- Enable **Bot Fight Mode** (free) — it skips "verified bots" and is tuned not
  to break normal browsers; monitor after enabling.
- **DDoS**: Cloudflare's L3/L4/L7 protection is automatic on proxied records;
  no config needed beyond proxying.
- **Security events**: enable Security → Events notifications to email; review
  weekly. Set alert on >100 blocked events/hour from one ASN/country.

## What NOT to do

- No aggressive "Under Attack" JS challenge on `/api/*` — it breaks
  `fetch()` clients and the bulk download flow.
- No IP allowlists (app is public).
- No geo-blocking without documented justification.
- Do not terminate TLS at Cloudflare with "Flexible" mode — use Full (strict).

## Deployment dependencies

- Vercel env: `ESPS_TRUSTED_PROXY=1`, `ESPS_ALLOWED_ORIGINS=https://<domain>`
  (plus localhost for dev), `ESPS_SECRET_KEY`, `ADMIN_USERNAME`,
  `ADMIN_PASSWORD`, `ESPS_COOKIE_SECURE=1`, `ESPS_ENV=production`,
  `ESPS_DB_PATH` → managed Postgres/SQLite-compatible store (SQLite on
  serverless `/tmp` loses data every cold start — use a persistent DB for
  admin/audit/rate-limit state).
- Vercel function timeout: bulk processing of 5,000 rows may exceed the
  default; set the function `maxDuration` appropriately or lower
  `MAX_BULK_ROWS` for serverless.

## Rollback

1. Cloudflare: set DNS record back to **DNS-only** (grey cloud) — traffic goes
   straight to Vercel; app keeps working because all controls are
   application-level.
2. Disable individual rules in Security → WAF → Custom rules (each rule is
   independently toggleable).
3. Unset `ESPS_TRUSTED_PROXY` only if the proxy is removed (otherwise rate
   limits key on the proxy IP and lock everyone out together — actually a
   fail-safe, but per-IP limits become global).
