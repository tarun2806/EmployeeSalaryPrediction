# Phase 5 — Remaining Issues

## Phase 6 (deployment — not started)

- PostgreSQL provisioning + `ESPS_DATABASE_URL`; run `alembic upgrade head` in
  production; wire external cron for `python app.py sweep`.
- Vercel `maxDuration`, gunicorn `--timeout`, Cloudflare DNS/WAF.
- Production env vars (`ESPS_SECRET_KEY` now required — already enforced).
- Persistent monitoring for the in-process metrics added in Phase 4.
- Model artifact signing (SHA256SUMS exists; no signature yet).
- Self-host Chart.js/font assets to remove CDN dependencies (privacy + latency).

## Production/operational (carried from Phase 4)

- In-process metrics reset on restart; SQLite write serialization (use PG).
- Audit retention is opt-in (`ESPS_AUDIT_RETENTION_DAYS`).
- Wall-clock request timeouts live at the platform layer, not Flask.

## ML limitations (carried from Phase 3)

- Conformal interval is an approximation (abs nonconformity), not guaranteed.
- Seniority-tail undercoverage (exp_band 11–15y ≈34%, director ≈37% coverage).
- Regression-to-mean bias; `posted_year` extrapolation risk.
- Legacy model is non-predictive (R² ≤ 0) — disclosed in model info.
- Temporal retraining of deployed quantile models pending approval.
- Future drift monitoring not implemented.

## Frontend (new, Phase 5)

- First-visit ~4 s model warmup delays populated selects/metrics (backend
  cost; consider keep-warm or skeleton states).
- `--faint` text color ~3.9:1 contrast — below WCAG AA for small text;
  recommend palette bump in a design pass.
- Charts lack text alternatives; no automated axe scan in CI.
- E2E gaps: expired-token UI, rate-limit UI, India-model UI variant, xlsx
  browser upload, visual-regression baselines.
- `confirm()`/`alert()` still used for destructive clears (accessible but
  unstyled); stepper lacks `aria-current="step"`.
- Two-profile test used browser contexts (equivalent storage isolation), not
  literal OS profiles.
