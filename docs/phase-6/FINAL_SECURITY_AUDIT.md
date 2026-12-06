# Final Security Audit (release scope)

Scope: anonymous public APIs, bulk tokens, admin auth, CSRF, rate limiting,
trusted proxies, uploads, exports, browser storage, XSS, CORS, CSP, headers,
SQLi, secrets, artifact integrity, deps, logging privacy, DB permissions,
deploy config. Prior audits: `docs/security/*` (Phases 1–4) — this pass
re-verifies release-relevant items after Phase 5/6 changes.

## Verified controls

| Area | Status | Evidence |
|---|---|---|
| Anonymous public predict/bulk/model-info | Open by design | E2E + tests exercise without auth |
| Bulk capability tokens | Unguessable `secrets.token_urlsafe(24)`, **hash-only** persisted, token = sole authorization, no listing endpoint | `tests/test_public_security.py` |
| Job enumeration | Impossible — no list route; 404 for unknown/expired tokens | tests |
| Admin auth | Session + role (`HR_ADMIN`/`SUPER_ADMIN`), login lockout, idle+absolute expiry | `tests/test_admin_auth.py` |
| CSRF | Token on state-changing admin/org/audit/auth routes | `AuthClient` + tests |
| Rate limiting | DB-backed atomic fixed window, **fails closed** on DB error; per-subject buckets (api/predict/bulk/login) | `tests/test_public_security.py`, pg_compat concurrency check |
| Trusted proxy | `ProxyFix` only when `ESPS_TRUSTED_PROXY=1`; XFF otherwise ignored | code + docs warn single-hop only |
| Upload validation | extension+MIME sanity, 5 MiB cap, 5000-row/100-col/cell-length caps, XLSX zip-bomb guard (64 MiB uncompressed) | `tests/test_public_security.py` |
| CSV/XLSX formula injection | export cells sanitized (leading `= + - @` handled) | Phase 2 export tests |
| Browser storage | IndexedDB only; **zero** localStorage/sessionStorage (grep-verified); tokens memory-only | `e2e/profile_isolation.py` |
| XSS | all dynamic DOM via `textContent`/DOM APIs; `innerHTML` only `=""` clears | Phase 5 security review |
| CORS | explicit origin allowlist (`ESPS_ALLOWED_ORIGINS`), default localhost only | config |
| CSP/security headers | app emits CSP + nosniff + frame options + HSTS-on-TLS | Phase 1/4 |
| SQL injection | SQLAlchemy ORM + parameterized `text()`; the one f-string (`_bounded_delete`) uses internal table/column literals with bound params — Bandit B608 reviewed, **accepted false positive** | bandit output |
| Secrets | `.env` gitignored/untracked; `.env.example` placeholders; no secrets in JS/logs; prod refuses missing `ESPS_SECRET_KEY` | git status + tests |
| Model integrity | SHA-256 manifest over 24 artifacts, fail-closed at load; path-escape + missing-file rejection; optional Ed25519 detached signature (prepared, unsigned release pending key) | `verify_artifacts.py`, tamper test |
| Dependency vulns | `pip-audit` clean on requirements.txt **and** requirements-dev.txt | this phase |
| SAST | Bandit `-ll`: 0 high; 2 medium — B608 (accepted FP above), B108 (string literal `"/tmp"` in a log check — FP) | bandit output |
| Logging privacy | structured logs; capability tokens never logged; audit events store metadata not payloads | code review |
| DB permissions | app uses single DSN role; recommend dedicated least-privilege PG role at provisioning (pending) | POSTGRESQL_PRODUCTION_SETUP.md |
| Deploy config | no auto-deploy; workflows read-only; no secrets in CI | `.github/workflows/*` |

## Public-surface leak check (explicit)

- Shared prediction history: **none server-side** (removed earlier phase;
  browser-local only).
- Bulk job enumeration: none (token-gated, no list).
- Employee spreadsheet contents: stored only inside ephemeral job rows,
  TTL-bounded, token-gated, deleted on expiry/sweep.
- Raw capability tokens: never persisted (hash only), never logged.
- Admin metrics: SUPER_ADMIN-only endpoint.
- DB info/paths/secrets: error responses are generic JSON; stack traces
  not exposed (`debug=False`, JSON error handler).

## Accepted findings

1. **B608 f-string SQL** in `_bounded_delete` — table/column names are
   module-internal literals; all values bound. Accepted.
2. **B108 `/tmp` string** — appears inside a production-warning log
   condition, not a temp-file path. Accepted.
3. **Unsigned manifest (current release)** — checksum gate active;
   signature support implemented; signing awaits release-key generation
   (account-owner action). Documented, not hidden.
4. **In-process metrics reset** — operational caveat, not a vuln.
5. **CDN deps** (Tailwind/Chart.js/Google Fonts) — supply-chain surface;
   self-hosting recommended post-release (Phase 5 carryover).

## Verdict

No new vulnerabilities introduced in Phase 5/6. Public anonymous
functionality remains fully open — no mandatory auth was added anywhere.
Release-blocking security work is **external**: signing-key generation,
Cloudflare/WAF enablement, TLS/proxy verification on the real host.
