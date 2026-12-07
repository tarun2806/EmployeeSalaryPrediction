# Final Release Checklist

Status key: ✅ done locally · ⏳ pending external/approval · ❌ not done

## Code & tests

- [x] ✅ Full pytest suite green — 232/232
- [x] ✅ Playwright E2E — 20/20 + isolation 11/11
- [x] ✅ PostgreSQL 16 compat — 14/14 (real DB, docker)
- [x] ✅ Bandit / pip-audit clean (accepted findings documented)
- [x] ✅ Artifact manifest verification — 24 artifacts, fail closed
- [x] ✅ Migration head `0003_window_end`, fresh+legacy+idempotent paths tested
- [x] ✅ Benchmarks re-measured and documented
- [x] ✅ 17 phase-6 docs written

## CI/CD

- [x] ✅ `ci.yml`, `e2e.yml`, `security.yml` — least-privilege, no deploy jobs
- [x] ✅ Postgres service job, Playwright job, artifact-integrity job
- [x] ✅ First CI runs on GitHub — `ci`, `security`, `e2e` all **green** on main `69add84`; docs-only follow-up `0dac35d` reruns pending observation
- [ ] ⏳ SHA-pin third-party action (`gitleaks-action`) before release
- [ ] ⏳ Branch protection rules configured (account-owner action)

## Production configuration

- [x] ✅ `gunicorn.conf.py` sized from measurements; `app:app` target
- [x] ✅ `.env.example` + ENVIRONMENT_VARIABLE_MATRIX.md complete
- [x] ✅ Prod strictness enforced in code (secret key, no tmp-SQLite, no
      generated admin password)
- [ ] ⏳ Provision host + PostgreSQL (paid/external — not done)
- [ ] ⏳ TLS cert + reverse proxy config on real host
- [ ] ⏳ `ESPS_TRUSTED_PROXY` verified against real hop count

## Operations

- [x] ✅ `python -m app sweep` bounded cleanup + schedule documented
- [x] ✅ Health/readiness/metrics endpoints inventoried
- [x] ✅ Monitoring/alerting plan documented (not yet wired — external)
- [x] ✅ Backup/restore procedures documented; local-equivalent exercise done
- [ ] ⏳ Provider backups/PITR enabled (external)
- [ ] ⏳ Restore drill against real PG dump (external)

## Model integrity

- [x] ✅ Manifest verification enforced at load + CI
- [x] ✅ Signing/verification tooling implemented + tested (opt-in)
- [x] ✅ Release keypair generated (private key kept outside repo at `~/.esps-release-keys/`); manifest signed; `release.pub` + `SHA256SUMS.sig` committed — signature gate ACTIVE
- [ ] ⏳ Owner: move private key into secret manager / restrict access

## Security / network

- [x] ✅ Final security audit documented; no new vulns; public surface open
- [ ] ⏳ Cloudflare proxy/WAF/TLS per CLOUDFLARE_RELEASE_CHECKLIST.md
- [ ] ⏳ DNS cutover (explicitly out of scope — no DNS changes made)

## Git

- [x] ✅ Working tree audited; secrets/local DBs/artifacts classified
- [x] ✅ `.gitignore` covers `.env`, `*.db`, `instance/`, `.venv/`, caches
- [x] ✅ Proposed commit plan delivered (see final report §L)
- [x] ✅ Committed and pushed — canonical multi-model main at `0dac35d` (fast-forward, no force); feature branch preserved

## Explicit non-actions (per constraints)

- No deploy, no DNS/Cloudflare changes, no paid resources, no external
  accounts, no production secrets handled. (Commit+push to main were
  explicitly authorized and completed — see POST_PUSH_VERIFICATION.md.)
