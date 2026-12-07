# IP-07 — Security Questions (Q&A)

## AuthN/AuthZ

**Q: How are passwords stored?**
werkzeug `generate_password_hash`/`check_password_hash` — salted adaptive hash (scrypt/pbkdf2). Never plaintext, never logged.

**Q: How do sessions work?**
DB-backed `sessions` table: raw token in HttpOnly cookie, `sha256(token)` as PK — DB never sees raw token. `expires_at` (12h), `last_seen_at` idle timeout (120min), `ip`/`user_agent` recorded. Revocable server-side.

**Q: How does brute-force protection work?**
`ESPS_LOGIN_MAX_ATTEMPTS=5` attempts → lockout `ESPS_LOGIN_LOCKOUT_SECONDS`; audit event on failures.

**Q: What are the roles?**
`SUPER_ADMIN` > `HR_ADMIN` > `HR_OPERATOR` > `HR_VIEWER` — `has_role`/`role_required` decorators enforce hierarchy.

**Q: How is multi-tenancy enforced?**
`org_query(Model)` injects `organization_id == session.org_id` on every tenant query; `get_org_resource` checks per-record org. Memberships via `organization_memberships`.

## CSRF, rate limits, uploads

**Q: How does CSRF protection work?**
Per-session `csrf_token` → `X-CSRF-Token` header on mutations → constant-time compare. Anonymous endpoints exempt (no ambient authority).

**Q: How does rate limiting work?**
DB fixed-window counters (`rate_limits` table): `rate_allow` increments, `rate_peek` checks. Per-IP via `_client_ip`, per-user via `_rate_subject`. Limits per route (predict 60/min etc.).

**Q: How are malicious uploads stopped?**
`_check_xlsx_zip` zip-bomb guard (64MB uncompressed cap before pandas), `MAX_CONTENT_LENGTH=5MB`, `MAX_BULK_ROWS=5000`, `MAX_BULK_COLS=100`, `MAX_CELL_CHARS=2000`.

**Q: How is CSV/XLSX formula injection prevented?**
`export._safe_cell` neutralizes leading `=`,`+`,`-`,`@` in exported cells.

## Transport, headers, secrets

**Q: What security headers are set?**
CSP, `X-Content-Type-Options: nosniff`, `X-Frame-Options`, `Referrer-Policy` — middleware in `create_app`.

**Q: How is CORS configured?**
`flask_cors` allowlist = `ESPS_ALLOWED_ORIGINS` only.

**Q: How is the session cookie secured?**
HttpOnly + `SESSION_COOKIE_SECURE` (`_cookie_secure()`: env override or auto-HTTPS via `request.is_secure`).

**Q: How is `ESPS_SECRET_KEY` handled?**
Required in prod (`_validate_config` raises — observed live as the Vercel 500 root cause). Dev: random per-process + warning. Never logged, never in repo (`.env` gitignored, `secret-scan` CI green).

**Q: How does ProxyFix stay safe?**
Only enabled when `ESPS_TRUSTED_PROXY` set — prevents `X-Forwarded-For` spoofing for rate-limit IP keys otherwise.

## Model & path security

**Q: Why is model verification fail-closed?**
`joblib.load` = pickle = arbitrary code execution. `_verify_model_manifest` checks SHA256 of every artifact AND Ed25519 signature on the manifest *before* any load; any mismatch → `load_all()` False → 503. This is the core supply-chain defense.

**Q: How is path traversal prevented?**
Static is Flask built-in (safe); manifest paths verified to stay inside `models/` (`target != root and root not in target.parents → raise`); `/static/../app.py` → 404 (tested).

**Q: How is SQL injection prevented?**
ORM parameterization everywhere; `text()` only in `_bounded_delete` with bound params.

## Honest residual risks (from threat table)

No IP-based lockout/CAPTCHA; no AV scanning; no token rotation on role change; CDN deps supply-chain; Ed25519 key custody manual. See doc 10.
