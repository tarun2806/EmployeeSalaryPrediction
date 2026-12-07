# Phase 6 — Remaining Issues

## Must fix before production (code-side: none blocking)

None identified. All local validation is green. The remaining items are
external configuration, not code defects.

## External infrastructure setup (owner action required)

1. **Host + PostgreSQL provisioning** — pick provider, create DB, TLS,
   least-privilege role. (POSTGRESQL_PRODUCTION_SETUP.md)
2. **DNS + Cloudflare** — proxy, Full(strict) TLS, WAF/rate limits per
   CLOUDFLARE_RELEASE_CHECKLIST.md. Verify `ESPS_TRUSTED_PROXY` hop count.
3. **Environment secrets** — `ESPS_SECRET_KEY`, DB credentials, admin
   credentials via secret manager → env file (0600). Never in repo/chat.
4. **Backups** — enable provider PITR/dumps; run first restore drill.
5. **Monitoring** — wire `/api/ready` + `/api/health` to an uptime checker;
   ship JSON logs somewhere; configure alerts per MONITORING_AND_ALERTING.md.
6. **Cleanup scheduler** — install cron/systemd timer for `python -m app sweep`.
7. **Model signing** — DONE post-integration: keypair generated, manifest
   signed, `release.pub`+`SHA256SUMS.sig` committed. Remaining: move private
   key (`~/.esps-release-keys/release.key`) into owner's secret manager.

## Manual account-owner actions

- Approve & execute the proposed commit sequence, then push.
- First GitHub Actions run review (workflows are prepared, unexecuted).
- Branch protection rules on `main`.
- SHA-pin `gitleaks/gitleaks-action` (and optionally all actions) to commits.
- Decide Vercel: keep config for demo/frontend-only or remove to avoid
  accidental serverless deploy of the full app.

## Optional improvements

- Prometheus `/metrics` endpoint (in-process counters reset per worker).
- Self-host Tailwind/Chart.js/fonts to remove CDN supply-chain surface.
- axe-core CI scan; visual regression baselines; expired-token/rate-limit/
  India-variant/xlsx E2E cases (Phase 5 carryover).
- Dockerfile for reproducible deploys (documented, not built).
- `alembic downgrade()` path test on staging before relying on rollback.

## ML limitations (carried forward, unchanged)

- Conformal intervals are an approximation; seniority-tail undercoverage.
- Regression-to-mean on extreme salaries; `posted_year` extrapolation risk.
- Legacy model has ~zero demonstrated holdout skill (documented in
  `models/legacy_meta.json`) — `v2-ibm` is active default.
- Temporal retraining and drift monitoring still pending.
- India model covers salary only (no attrition), single-dataset scope.

## Known benign warnings

604 pytest warnings — SQLAlchemy 2.x datetime-adapter deprecation,
`datetime.utcnow()` deprecations in tests, sklearn feature-name warnings.
Cosmetic; schedule cleanup, not release-blocking.
