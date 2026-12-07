# 10 — Security & Authentication Explanation

*Every protection below is verified in source. Nothing claimed without a citation.*

## Authentication

- **Password storage:** werkzeug `generate_password_hash`/`check_password_hash` ( salted, adaptive hash — `security.py` / `routes/auth.py`).
- **Login:** `POST /api/auth/login` → verify → create `Session` row. `token_hash = SHA-256(raw_token)` stored — **the raw token never touches the DB**. Cookie carries raw token.
- **Session model:** DB-backed (`sessions` table) — survives nothing on ephemeral SQLite but is revocable server-side on Postgres. `expires_at` (12h default `ESPS_SESSION_HOURS`), `last_seen_at` idle timeout (`ESPS_SESSION_IDLE_MINUTES`=120), `ip_address`, `user_agent` recorded.
- **Brute force:** `ESPS_LOGIN_MAX_ATTEMPTS=5` → lockout `ESPS_LOGIN_LOCKOUT_SECONDS`; audit event written.
- **Session resolution:** `load_session`/`_resolve_session` (`security.py`) — hash cookie → DB row → check expiry/idle → attach user/org/role.

## Authorization (RBAC)

- **Roles:** `SUPER_ADMIN` > `HR_ADMIN` > `HR_OPERATOR` > `HR_VIEWER` (ordered; `has_role`/`role_required` decorators).
- **Org scoping:** `org_query()` filters every tenant query by `session.organization_id`; `get_org_resource` enforces per-record org match — **prevents cross-tenant access**.
- **Admin surfaces:** `/api/admin/*` requires `SUPER_ADMIN`; `/api/org/members*` requires `HR_ADMIN`+ within own org.

## CSRF

- `require_csrf` decorator on mutating authed endpoints; token stored per-session (`sessions.csrf_token`), sent as `X-CSRF-Token` header, compared constant-time. Anonymous endpoints (predict, bulk process) exempt by design.

## Rate limiting

- DB-backed fixed-window counters (`rate_limits` table, `window_end` epoch). `rate_allow`/`rate_peek`/`rate_reset_prefix` in `ratelimit.py`; `_client_ip` honors `X-Forwarded-For` only behind trusted proxy.
- Limits: API 300/min, predict 60/min, bulk 20/min, scenario 120/min, analytics 30/min.

## Input validation & upload security

- `_validate_predict_payload` — strict field whitelist, type coercion (`_as_int/_as_float/_as_choice`), range checks → 422.
- **XLSX zip-bomb guard:** `_check_xlsx_zip` enforces `XLSX_MAX_UNCOMPRESSED=64MB` before pandas parses (`bulk.py`).
- **Size/shape limits:** `MAX_CONTENT_LENGTH=5MB`, `MAX_BULK_ROWS=5000`, `MAX_BULK_COLS=100`, `MAX_CELL_CHARS=2000`.
- **CSV injection:** `export._safe_cell` neutralizes formula-leading chars (`=`,`+`,`-`,`@`) in exports.
- **Path traversal:** static handler is Flask built-in; `/static/../app.py` → 404 (tested).

## Transport & browser security

- `SESSION_COOKIE_SECURE` — Secure flag per `_cookie_secure()` (env `ESPS_COOKIE_SECURE` or auto-HTTPS).
- **Security headers** middleware: CSP, `X-Content-Type-Options: nosniff`, `X-Frame-Options`, `Referrer-Policy` (set in `create_app`).
- **CORS:** `flask_cors` restricted to `ESPS_ALLOWED_ORIGINS`.
- **ProxyFix** only when `ESPS_TRUSTED_PROXY` — prevents X-Forwarded-For spoofing otherwise.

## Secret & config management

- `ESPS_SECRET_KEY` — **required in production** (`_validate_config` raises; `VERCEL` or `ESPS_ENV=production` triggers). Dev gets random per-process key + warning. Never logged.
- `_validate_config` also warns on: ephemeral `/tmp` SQLite in prod, non-Postgres DB in prod, invalid numeric env values.
- `.env` gitignored; `.env.example` documents all 29 `ESPS_*` vars; no secrets in repo (verified — `secret-scan` CI job green).

## Model artifact security

- SHA-256 per artifact + Ed25519 signature on `SHA256SUMS` + `release.pub` — verified **before any `joblib.load`** (pickle = code-exec risk). Fail-closed.
- This is the strongest control in the system: it makes the model supply chain tamper-evident.

## Threat overview

| Threat | Existing protection | Remaining limitation |
|---|---|---|
| Credential stuffing / brute force | attempt counter + lockout, audit | per-username only; no IP-based lockout, no CAPTCHA |
| Session hijack | HttpOnly+Secure cookie, DB session, idle timeout | no token rotation on privilege change (verify) |
| CSRF | per-session token on mutations | anonymous endpoints exempt (acceptable — no ambient authority) |
| Tenant data leak | `org_query` + `get_org_resource` | depends on every query using the helpers (audit-verified) |
| Malicious upload (zip bomb, huge file, formula injection) | unzip size guard, row/col/cell caps, `_safe_cell` | no AV scanning; CSV parsing is pandas-default |
| Model tampering / malicious pickle | SHA256 + Ed25519 fail-closed | private key custody is owner responsibility |
| Rate abuse / DoS | DB fixed-window limits per route | in-memory+DB hybrid; distributed attack needs edge limiting (Cloudflare documented) |
| SQL injection | SQLAlchemy ORM parameterization everywhere | `text()` used only in `_bounded_delete` with bound params (verified) |
| XSS | Jinja autoescape + CSP + `textContent` rendering in app.js | CDN deps (Tailwind/Chart.js/Fonts) are supply-chain surface — documented |
| Secret leakage | env-only secrets, `.env` ignored, never logged | `ESPS_SECRET_KEY` rotation procedure documented but manual |
| Ephemeral DB data loss | loud prod warning | demo-acceptable; Postgres required for real use |

## Security testing evidence

`tests/test_security_hardening.py` (27 tests), `test_public_security.py` (18), `test_admin_auth.py` (12), `test_history_rbac.py` (7) — all green. CI `security.yml`: bandit `-ll`, pip-audit, secret-scan, artifact integrity — all pass on `main`.
