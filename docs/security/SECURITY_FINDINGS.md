# Security Findings Register

Audit of the current repository state (post public-access refactor). Every
finding was verified against source; severities reflect exploitability in the
deployed configuration (Vercel + optional Cloudflare).

| ID | Severity | Location | Finding | Status |
|----|----------|----------|---------|--------|
| F-01 | High | `app/main.py` bulk routes (pre-hardening) | Uploaded CSV/XLSX parsed with no column-count, cell-length, or decompression limits → memory/CPU exhaustion via crafted sheet | **Fixed** — `MAX_BULK_COLS`, `MAX_CELL_CHARS`, `XLSX_MAX_UNCOMPRESSED` zip-bomb guard |
| F-02 | High | `app/main.py` `/api/predict`, `/api/bulk_predict` | NaN/Infinity and wrong-type JSON values could reach `float()`/model or produce invalid JSON output | **Fixed** — `math.isfinite` checks in `_as_int`/`_as_float`, `_finite_float`, India-predict validation |
| F-03 | Medium | `app/main.py` `_scenario_calc` | `increment_pct`/`dept_increments`/`budget`/`cap` accepted NaN, huge dicts, non-numeric strings | **Fixed** — `_finite_float` bounds + ≤100 dept entries |
| F-04 | Medium | `app/main.py` `_seed_admin` | Generated admin password written to logs when `ADMIN_PASSWORD` unset | **Fixed** — refused in production (`VERCEL`/`ESPS_ENV=production`); dev-only warning remains |
| F-05 | Medium | `app/main.py` bulk_predict | Legacy endpoint bypassed shared upload validation and concurrency cap | **Fixed** — now uses `_read_upload(allow_xlsx=False)` + `BULK_SEM` |
| F-06 | Medium | `app/main.py` all 429 paths | No `Retry-After` header; rate-limit hits not consistently logged | **Fixed** — `_rate_limited()` sets `Retry-After: 60` (or lockout window) and logs a security event |
| F-07 | Low | `app/main.py` requests | No request correlation ID | **Fixed** — `X-Request-ID` generated/echoed, embedded in error JSON |
| F-08 | Low | `app/main.py` `/api/model` | Duplicate `salary_unit` key silently overwrote India unit | **Fixed** earlier this phase |
| F-09 | Info | repo | `models/*.pkl`, `data/*.csv`, `ml_results/*.json` are committed to git | Accepted — first-party artifacts in a private repo; integrity now enforced via `models/SHA256SUMS` |
| F-10 | Info | `app/main.py` | Pickle deserialization is inherently unsafe if artifacts are tampered | Mitigated — SHA-256 manifest verified before every load; documented "never load untrusted pickles" |
| F-11 | Low | deployment | SQLite single-writer; rate_limits/bulk_jobs grow between sweeps | Accepted at current scale; sweep is opportunistic — add scheduled cleanup for production |
| F-12 | Low | `app/main.py` | `datetime.utcnow()` deprecation warnings | Cosmetic; no security impact |
| F-13 | Info | infra | No WAF/DDoS edge in front of app by default | Pending manual action — see CLOUDFLARE_CONFIGURATION.md |
| F-14 | Info | `vercel.json` | All routes proxy to `app/main.py`; no static-asset CDN offload | Accepted — small site |

## Verified non-issues (checked, no action needed)

- **SQL injection**: all queries via SQLAlchemy ORM; sole raw SQL uses bound
  params. SQLi strings in predict/job-token fields → 422/404 (tested).
- **XSS**: frontend renders via `textContent` only; regression test asserts no
  unsafe `innerHTML` assignments; CSP restricts script sources.
- **CSRF**: public API uses no ambient credentials (job tokens are explicit
  bearer capabilities in URLs/headers, not cookies) → correctly exempt;
  admin cookie-auth routes enforce `X-CSRF-Token`.
- **Job enumeration**: no list endpoint; tokens are 192-bit, hashed at rest,
  uniform 404 for all failure modes.
- **Path traversal / file exposure**: only `/static/*` is served; tests assert
  `/models/*`, `/data/*`, `/history.db`, `/.env`, `/app/main.py`, `../` → 404/405.
- **Secrets in repo**: `.env`, `*.db`, `instance/` git-ignored; no `.env` in
  git history; no hardcoded credentials found.
- **Dependencies**: `pip-audit -r requirements.txt` → no known vulnerabilities
  (run 2026-12-06).
- **Static analysis**: `bandit -r app/main.py ml/ -ll` → 0 medium+ findings.
