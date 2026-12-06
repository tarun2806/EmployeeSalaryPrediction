# Cloudflare Release Checklist

Companion to `docs/security/CLOUDFLARE_CONFIGURATION.md` (detailed rule
recommendations — still accurate). **Nothing here has been applied.** All
items are account-owner actions pending approval. Do not change DNS,
nameservers, or Cloudflare settings without an explicit maintenance window.

## Pre-flight (verify, don't assume)

- [ ] Current DNS records and proxy status (orange/gray cloud) documented.
- [ ] Origin is the chosen host (persistent WSGI server, NOT Vercel serverless
      for production — see PRODUCTION_DEPLOYMENT_GUIDE.md).
- [ ] `ESPS_TRUSTED_PROXY` set correctly for the real hop count:
      `client → Cloudflare → (nginx) → gunicorn`. `ProxyFix(x_for=1)`
      consumes ONE forwarded hop — with both CF and nginx appending headers,
      verify `request.remote_addr` in logs shows real client IPs, not
      private ranges. If nginx is the only proxy and CF is DNS-only, keep
      `ESPS_TRUSTED_PROXY=1` at nginx only and do NOT enable CF proxy, or
      adjust `x_for` accordingly.

## DNS & TLS

- [ ] Apex/www proxied (orange cloud) once origin is stable.
- [ ] SSL/TLS mode **Full (strict)** — origin must present a valid cert
      (Let's Encrypt or Cloudflare Origin Cert).
- [ ] Edge certificates: Universal SSL on; minimum TLS 1.2.
- [ ] "Always Use HTTPS" on; Automatic HTTPS Rewrites on.
- [ ] HSTS: enable at edge **after** confirming all subdomains are HTTPS
      (app also emits HSTS on TLS responses — avoid double-max-age surprises).

## WAF / rate limiting (per existing doc, verify before enabling)

- [ ] Cloudflare Managed Ruleset enabled (free tier OK), start in
      log/simulate for 24 h, then block high-confidence.
- [ ] Rate limits mirroring app buckets: `/api/*` 300/min, `/api/predict`
      60/min, `/api/bulk/process` + `/api/bulk_predict` 20/min per IP.
- [ ] `Content-Length > 5 MiB` block on `/api/bulk/*`.
- [ ] Non-GET/POST/OPTIONS block on `/api/*`.
- [ ] Bot Fight Mode (free) — evaluate false positives on the public
      predict/bulk UI first (simulate mode).

## Security headers (verify app emits; edge can add missing)

- [ ] CSP as configured in app (no `unsafe-inline` regressions for the
      vanilla JS + Tailwind CDN — CDN scripts require the existing policy;
      review before tightening).
- [ ] `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `X-Frame-Options`
      / `frame-ancestors` — confirm via `curl -I`.

## Logging & alerting

- [ ] Enable Cloudflare Analytics + Logpush (or dashboard alerts) for:
      5xx rate, 429 spikes, WAF blocks, bandwidth anomalies.
- [ ] App-side: structured logs (`ESPS_LOG_FORMAT=json`), alert on
      `/api/ready` failures and cleanup errors (see MONITORING_AND_ALERTING.md).

## Rollback

- [ ] DNS: grey-cloud (DNS-only) instantly bypasses CF proxy — keep origin
      cert valid so direct hits still work during incident.
- [ ] WAF: rules are individually disableable; keep a "disable all custom
      rules" runbook step.
- [ ] App rollback: previous release + DB backup restore path documented in
      DATABASE_MIGRATION_RUNBOOK.md.

## Post-cutover verification

- [ ] `curl -I https://<domain>/api/health` → 200, `cf-ray` header present.
- [ ] Anonymous predict flow end-to-end through the domain.
- [ ] Bulk upload of the provided template CSV succeeds.
- [ ] History (IndexedDB) unaffected; no cookies set for anonymous users.
- [ ] Rate limit triggers correctly at edge AND app (429 with `Retry-After`).
