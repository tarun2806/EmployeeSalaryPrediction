# Canonical Architecture

**Product direction (owner-decided):** the multi-model Employee Salary
Prediction System — the Phase 1–6 implementation on
`feature/aurora-phase-1-foundation` — is canonical. The India-only
consolidation on `main` was audited and rejected
(`MAIN_BRANCH_DIVERGENCE_AUDIT.md`); the India salary model survives as a
supported registry version.

## Request path

```
browser (templates/index.html + static/app.js, static/history.js)
  → Flask app (app/main.py, create_app() factory; wsgi.py exposes app for gunicorn)
      → security middleware: security headers, CORS allowlist, ProxyFix
        (only when ESPS_TRUSTED_PROXY=1), per-subject DB rate limiting
      → public APIs: /api/predict, /api/model, /api/bulk/* (token-gated
        ephemeral jobs), /api/health, /api/ready
      → admin APIs: /api/auth/*, /api/admin/*, /api/org/*, /api/audit/*
        (session + RBAC + CSRF)
      → DB: SQLAlchemy (app/db_models.py) — SQLite dev / PostgreSQL prod;
        Alembic migrations head 0003_window_end
      → ML: models/registry.json → active version → ml/india_infer.py
        (india_salary kind) or joblib artifacts + le/scalers (standard kind)
      → integrity: models/SHA256SUMS verified before any unpickle;
        optional Ed25519 detached signature (ml/artifact_signing.py)
```

## Layers

| Layer | Location | Responsibility |
|---|---|---|
| HTTP/API | `app/main.py` | routes, validation, rate limits, bulk pipeline, exports, admin |
| WSGI | `wsgi.py` | `from app import app` — stable server entry point |
| Server config | `gunicorn.conf.py` | workers/preload/timeouts sized from benchmarks |
| Data model | `app/db_models.py` | organizations, users, memberships, sessions, audit_events, bulk_jobs, rate_limits |
| Migrations | `migrations/` + `alembic.ini` | schema evolution; upgrade at boot + `alembic` CLI |
| Money/period | `app/salary_utils.py` | Decimal validation, monthly↔annual, currency/unit metadata |
| ML training | `ml/train_eval.py`, `ml/india_pipeline.py`, `ml/synthetic_generator.py`, `ml/datasets.py` | offline pipelines → versioned artifacts |
| ML inference | `ml/india_infer.py` + joblib artifacts | quantile salary + attrition risk per active version |
| ML audit | `ml/phase3_audit.py` | dataset/leakage/comparison/interval evidence → `ml_results/` |
| Signing | `ml/artifact_signing.py`, `scripts/verify_artifacts.py` | Ed25519 sign/verify, CI checksum gate |
| Frontend | `templates/index.html`, `static/app.js`, `static/history.js` | vanilla JS SPA-ish tabs; IndexedDB history |
| Tests | `tests/` (pytest), `e2e/` (Playwright, pg_compat, bench) | all suites green |
| CI | `.github/workflows/` | ci, e2e, security — least privilege, no deploys |
| Docs | `docs/` | subject reports (salary/ml/backend/frontend/release), security, architecture, deployment |

## Key invariants

- Public anonymous functionality stays open; admin areas are session+RBAC.
- Bulk jobs are ephemeral (TTL), token-capability-gated, hash-only stored.
- Model artifacts fail closed on checksum/signature mismatch.
- Salary math is Decimal-based with explicit period/currency metadata.
- No mandatory login anywhere in the public path.
