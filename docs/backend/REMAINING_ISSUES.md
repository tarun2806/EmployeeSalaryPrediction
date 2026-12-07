# Phase 4 Remaining Issues

## Phase 5 / Phase 6 (product)

- Native-period scenario toggle (Phase 2 carry-forward).
- Optional India quantile retrain under the Phase 3 temporal protocol.
- Drift monitoring implementation (designed in Phase 3, not built).

## External infrastructure (prepared, pending provisioning)

- **PostgreSQL provisioning**: code + migrations + driver are ready;
  `ESPS_DATABASE_URL` must be set to a real instance. TLS via `sslmode`.
- **Scheduled cleanup**: `python -m app sweep` works; cron/systemd/Vercel
  Cron wiring is deployment-side. A protected HTTP sweep endpoint for
  Vercel Cron is NOT implemented (would need auth design).
- **Vercel config**: `maxDuration` bump for bulk; `vercel.json` unchanged
  this phase (deployment change deferred).
- **Cloudflare DNS/WAF**: untouched per constraints.
- **Model artifact signing**: manifest remains unsigned (Phase 3 carry).

## Production deployment

- Request wall-clock timeouts live at WSGI/proxy layer — document per
  platform (gunicorn `--timeout`, Vercel `maxDuration`); Flask cannot
  hard-kill running Python.
- SQLite write serialization: fine for dev/small deploys; production should
  be PostgreSQL (enforced only by warning, not mandate — deliberate, since
  existing Vercel deploys still use `/tmp` SQLite).
- Audit-event retention is opt-in (`ESPS_AUDIT_RETENTION_DAYS`); default
  retains indefinitely — confirm compliance requirements before enabling
  deletion.
- In-process metrics reset on restart; no external metrics pipeline.

## ML limitations (carried from Phase 3)

- Conformal calibration constant approximates deployed models; seniority-
  tail interval undercoverage; regression-to-mean bias at salary extremes;
  `posted_year` extrapolation; unsigned manifest; legacy model non-
  predictive (documented in metadata).

## Minor / accepted

- `test`-code still calls `datetime.utcnow()` (deprecation warnings in
  tests only — cosmetic).
- sqlite3 "default datetime adapter" DeprecationWarning on writes —
  cosmetic; SQLAlchemy renders values correctly.
- `_migrate_schema` + `_ensure_model_columns` overlap intentionally
  (idempotent belt-and-suspenders for unknown legacy shapes).
- `history` table retained though server-side prediction history was
  removed in Phase 1 — schema kept for compatibility; rows are inert.
