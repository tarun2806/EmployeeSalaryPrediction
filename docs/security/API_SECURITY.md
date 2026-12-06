# Public API Security

All public endpoints are anonymous. This document describes the controls that
apply to them; admin endpoints are covered in SECURITY_ARCHITECTURE.md.

## Endpoint inventory

| Method & path | Purpose | Limits |
|---|---|---|
| `GET /` | SPA shell | static |
| `GET /api/health` | liveness | global API bucket |
| `GET /api/model` | model metadata/categories | global API bucket |
| `POST /api/predict` | single prediction | 60/min per IP + global 300/min |
| `POST /api/bulk_predict` | legacy CSV bulk predict | 20/min + `BULK_SEM` |
| `GET /api/bulk/template` | template download | global |
| `POST /api/bulk/validate` | parse+validate only | 60/min |
| `POST /api/bulk/process` | ephemeral bulk job | 20/min + `BULK_SEM` |
| `GET /api/bulk/jobs/<token>` | job detail | token capability |
| `POST /api/bulk/jobs/<token>/scenario` | increment scenario | token capability |
| `GET /api/bulk/jobs/<token>/export` | CSV/XLSX export | token capability |
| `DELETE /api/bulk/jobs/<token>` | early revoke | token capability |
| `GET /api/analytics/summary` | constant zero payload | global |

## Request protection

- **Size**: Flask `MAX_CONTENT_LENGTH` = 5 MB; JSON and uploads share it → 413.
- **Validation**: `_validate_predict_payload` enforces types, integer/float
  ranges, finite numbers (`math.isfinite`), categorical membership, and string
  lengths. Unknown fields are ignored (not reflected). India-model endpoint
  validates title/experience/city/seniority/industry types and lengths before
  inference.
- **Scenario**: `increment_pct`, `dept_increments` (≤100 entries), `budget`,
  `cap` are range- and finiteness-checked (`_finite_float`).
- **Timeouts**: no per-request wall-clock timeout exists in Flask; bound the
  blast radius with row/column/cell limits, `BULK_SEM`, and put a reverse-proxy
  timeout in front (Cloudflare `proxy_read_timeout`, or gunicorn `--timeout 30`
  if self-hosting).
- **Concurrency**: `BULK_SEM` = 4 concurrent bulk jobs; excess → 503 `BUSY`.
- **Errors**: uniform `_json_error` payloads `{error, code, request_id}`; no
  stack traces; tested for leakage.

## Rate limiting

DB-backed fixed windows (see SECURITY_ARCHITECTURE.md table). Every 429 carries
`Retry-After`. Hits are logged as `Rate limited: ip=… path=… code=…`.

`X-Forwarded-For` is ignored unless `ESPS_TRUSTED_PROXY=1` (installs
`ProxyFix(x_for=1)`). Only enable when the app sits behind a proxy that
overwrites (not appends) client IPs — i.e., Cloudflare or your own LB.

## CORS

`flask-cors` with an explicit allowlist (`ESPS_ALLOWED_ORIGINS`, default
`http://localhost:5000,http://127.0.0.1:5000`). No wildcard origin is ever
emitted; `supports_credentials=True` is needed only for the cookie-auth admin
API. Browser same-origin use needs no CORS at all.

## Security headers

See SECURITY_ARCHITECTURE.md "Headers". CSP allows only `'self'` plus the
Tailwind/Chart.js CDNs the UI actually loads; `connect-src 'self'` prevents
exfiltration to third parties.

## What rate limiting does NOT do

It does not stop distributed/volumetric DDoS, credential stuffing against the
admin login (mitigated separately by per-account+IP lockout), or slow-loris
style attacks (mitigate at the edge / proxy timeout). See
CLOUDFLARE_CONFIGURATION.md.
