# Security Architecture

Employee Salary Prediction System — public, anonymous, single-tenant Flask app.

## Trust model

- **No public-user accounts.** Prediction, bulk upload, scenario calculation and
  exports require no login. There is no registration, no org onboarding, no
  subscription.
- **Admin surface is separate.** `/api/auth/*`, `/api/org/*`, `/api/admin/*` and
  `/api/audit` require an authenticated session with RBAC
  (SUPER_ADMIN / OWNER / HR_ADMIN / HR_VIEWER). Ordinary visitors get 401/403.
- **No server-side public history.** `/api/history*` does not exist (404).
  Prediction and bulk-job *summaries* live in the visitor's browser
  (IndexedDB, `static/history.js`). Uploaded spreadsheets and per-employee
  result rows are never persisted beyond the ephemeral job TTL.

## Request pipeline (per request)

1. `_request_id` — accept a well-formed `X-Request-ID` (≤64 chars,
   `[A-Za-z0-9_-]`) or generate `secrets.token_hex(8)`; echoed on every response
   and embedded in error payloads as `request_id`.
2. `_global_rate_limit` — fixed-window per-IP limit (`api:{ip}`, 300/min)
   backed by the `rate_limits` table (`INSERT … ON CONFLICT` + conditional
   `UPDATE`, atomic under concurrency). 429 responses carry `Retry-After`.
3. `_load_session` — resolves the admin session cookie; sets
   `g.user/g.membership/g.org_id` when present. Public endpoints ignore it.
4. `_csrf_guard` — only for state-changing requests under
   `/api/admin|org|audit|auth` **with** a session; public endpoints are
   stateless (no ambient credentials) and exempt by design.
5. Route handler → `_security_headers` + `X-Request-ID` after-request hooks.

## Bulk job isolation

- `POST /api/bulk/process` returns a `job_token` (192-bit
  `secrets.token_urlsafe(24)`); only its SHA-256 (`token_hash`) is stored.
- There is **no job listing endpoint**. Detail/scenario/export/delete routes
  (`/api/bulk/jobs/<token>…`) resolve the token to a job; unknown, malformed,
  expired or non-ephemeral tokens all return an identical 404.
- Jobs expire after `ESPS_BULK_JOB_TTL_MINUTES` (default 30). `_sweep_expired_jobs`
  deletes expired rows on job access and on each process call; `DELETE` allows
  early revocation.
- The token is a bearer capability (private-link model). It is kept only in the
  originating page's memory; it is never written to cookies, localStorage, or
  logs.
- `BULK_SEM` (bounded semaphore, `ESPS_BULK_CONCURRENCY`, default 4) caps
  concurrent bulk processing; excess requests get 503 immediately.

## Upload pipeline

`_read_upload()` is the single parser for `/api/bulk/{validate,process}` and
`/api/bulk_predict` (csv-only):

- Size: `MAX_CONTENT_LENGTH` = 5 MB (Flask-enforced + explicit read cap) → 413.
- Extension allowlist `.csv`/`.xlsx` → 415. Filename/MIME from the browser are
  never trusted; extension only selects the parser.
- Magic bytes: `.xlsx` must start with `PK` (ZIP); `.csv` must not start with
  `PK` and must not contain NUL bytes in the first 8 KiB.
- XLSX zip-bomb guard: summed uncompressed entry sizes must be ≤
  `XLSX_MAX_UNCOMPRESSED` (64 MiB) → 413.
- Rows ≤ `MAX_BULK_ROWS` (5000) → 413; columns ≤ `MAX_BULK_COLS` (100) → 422;
  any cell > `MAX_CELL_CHARS` (2000) → 422.
- Parse failures → 422 `MALFORMED_FILE`; empty → 422.
- Bytes live only in memory; nothing is written to disk. Uploaded records are
  never used for training.

## Model artifact protection

- `models/`, `data/`, `ml_results/`, `history.db`, `.env`, `instance/` are not
  under `static/` and no route serves arbitrary files (verified by tests).
- `models/SHA256SUMS` lists SHA-256 of every artifact; `load_all()` verifies all
  entries before any `joblib.load` (fail-closed on mismatch/missing file).
  Regenerate with the command in `docs/security/UPLOAD_SECURITY.md` §manifest.
- Pickle is only ever loaded from the first-party `models/` tree; the manifest
  detects tampering/corruption. Never add untrusted `.pkl` files.

## Database

- SQLite at `history.db` (or `ESPS_DB_PATH`; `/tmp/history.db` on Vercel).
  File is git-ignored; not web-accessible.
- All queries go through SQLAlchemy ORM with bound parameters. The only raw SQL
  is the rate limiter (`rate_limits` table) using `:param` binding.
- Tables: `bulk_jobs` (ephemeral), `rate_limits`, `sessions`, `users`,
  `organizations`, `organization_memberships`, `audit_events`.
  `prediction_history` exists in the model but is never written.

## Secrets

- `.env` is git-ignored; `.env.example` documents every variable with
  placeholders. `_load_dotenv()` never overrides real env vars and never logs
  values.
- `ESPS_SECRET_KEY` signs Flask sessions; a random per-process key is used with
  a warning when unset (sessions won't survive restarts — set it in prod).
- `ADMIN_PASSWORD` seeds the first SUPER_ADMIN. If unset **in production**
  (`VERCEL` or `ESPS_ENV=production`) no admin is seeded rather than emitting a
  generated credential. In dev a one-time password is logged once.

## Headers (every response)

`Content-Security-Policy` (`default-src 'self'`; CDN allowlist for Tailwind +
Chart.js only), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
`Referrer-Policy: strict-origin-when-cross-origin`,
`Permissions-Policy: camera=(), microphone=(), geolocation=()`,
`X-Request-ID`, HSTS when the request is TLS.

CORS: explicit origin list via `ESPS_ALLOWED_ORIGINS` (default localhost only).
No wildcard; `supports_credentials=True` is required for the cookie-auth admin
API but origins are never `*`.

## Rate limits (defaults, per minute window)

| Bucket | Limit | Scope |
|---|---|---|
| `api:{ip}` | 300 | all `/api/*` |
| `predict:{user-or-ip}` | 60 | `/api/predict` |
| `bulk:{user-or-ip}` | 20 | `/api/bulk_predict` |
| `bulkval:{user-or-ip}` | 60 | `/api/bulk/validate` |
| `bulkproc:{user-or-ip}` | 20 | `/api/bulk/process` |
| `loginfail:{ip}:{user}` | 5 / 300 s | admin login lockout |

Identity is `u<id>` for admin sessions, else client IP. `X-Forwarded-For` is
honored **only** when `ESPS_TRUSTED_PROXY=1` installs `ProxyFix` — i.e. only
behind a proxy you control (see CLOUDFLARE_CONFIGURATION.md).

Rate limiting is DB-backed (works across processes on one DB) but is **not** a
DDoS defense; edge protection is Cloudflare's job (see that doc). In-memory
fallbacks are not used.

## Logging & monitoring

Structured `logging` to stderr. Security events logged: rate-limit rejections
(with IP + path + code), upload rejections (size/parse), login success/failure/
lockout, admin mutations (also persisted to `audit_events`).

Never logged: passwords, session tokens, CSRF tokens, employee names, salaries,
uploaded file contents, cookies. Request IDs correlate a request across log
lines when added to call sites.

Operational queries (SQLite):

```sql
-- rate-limit pressure by key
SELECT key, SUM(count) FROM rate_limits GROUP BY key ORDER BY 2 DESC LIMIT 20;
-- recent rejections in logs
-- grep 'Rate limited' app.log
```
