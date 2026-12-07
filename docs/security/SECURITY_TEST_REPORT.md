# Security Test Report

Generated from actual test runs on 2026-12-06 against the current working tree.

## Suites

| File | Tests | Covers |
|---|---|---|
| `tests/test_public_security.py` | 18 | anonymous predict/bulk/scenario/validate/template, cross-client enumeration resistance, token-guess 404s, expiry, early delete, oversized/malformed/empty uploads, row limit, rate limits, concurrent uploads, security headers, CORS |
| `tests/test_security_hardening.py` | 27 | NaN/Infinity (typed + JSON-literal), wrong types, unknown fields, scenario bounds, CSV NUL/PK signatures, XLSX zip signature + zip-bomb guard + valid xlsx, column/cell limits, legacy bulk_predict hardening, X-Request-ID echo + error payloads, Retry-After, XFF spoof resistance, sensitive-file 404s, model manifest verify/tamper/path-escape, SQLi/XSS/error-leak checks |
| `tests/test_history_rbac.py` | 7 | stateless predict, no PII persisted, `/api/history` gone, analytics zero, no job listing, DOM safety, IndexedDB module |
| `tests/test_admin_auth.py` | 12 | admin login/logout/session expiry/idle, RBAC, org isolation, CSRF, lockout |
| `tests/test_bulkplan.py` | ~10 | template, validate, process→token flow, scenario, budget warning, CSV/XLSX export, formula injection |
| `tests/test_predict.py`, `test_bulk.py`, `test_models.py`, `test_model_versions.py`, `test_india_infer.py`, `test_india_pipeline.py` | remainder | functional regression incl. India model path |

## Latest full-suite result

`python -m pytest tests/ -q` → **127 passed, 0 failed** (68s, 2026-12-06).

## Static & dependency checks (executed)

- `bandit -r app/main.py ml/ -ll -q` → **0 medium+ findings** (1 low B108
  suppressed with justification: Vercel ephemeral `/tmp`).
- `pip-audit -r requirements.txt` → **No known vulnerabilities found**
  (pip-audit 2.10.1, 2026-12-06).
- Secret scan: `.env`, `*.db`, `instance/` git-ignored; `git log -- .env`
  empty; no hardcoded credentials in tracked files.

## Coverage gaps / manual verification still required

- **Browser-local history** (IndexedDB persistence across refresh/restart,
  per-profile isolation, storage-unavailable fallback): logic is client-side;
  covered by code review + `test_history_rbac.py` static checks. Manual
  browser verification recommended (two profiles).
- **Concurrent load behavior** under real multi-process deployment: tested
  with threads against one process; production multi-instance rate limiting
  depends on the shared DB (SQLite = single writer — use Postgres).
- **Cloudflare rules**: documented but not applied — cannot be tested until
  configured (see CLOUDFLARE_CONFIGURATION.md).
- **XLSX parser edge cases** beyond zip-bomb/size: openpyxl/pandas handle
  malformed internals → generic 422; fuzzing not performed.
