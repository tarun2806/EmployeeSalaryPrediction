# Phase 6 — Release Audit

Date: 2026-02 (local). Branch `feature/aurora-phase-1-foundation`, base HEAD `4e7fe62`.
All work is **uncommitted**; nothing pushed, deployed, or externally configured.

## Scope verified present (Phases 0–5)

| Area | Evidence |
|---|---|
| Flask backend | `app/main.py` (~2,600 lines), `create_app()` factory, `app:app` for WSGI |
| DB layer | `app/db_models.py` (SQLAlchemy), Alembic `migrations/` head `0003_window_end` |
| Salary math | `app/salary_utils.py` (Decimal money, period conversion, validation) |
| ML inference | `ml/india_infer.py`, legacy sklearn artifacts in `models/` |
| Model integrity | `models/SHA256SUMS` (24 artifacts), unsigned manifest + optional detached Ed25519 signature gate (`ml/artifact_signing.py`) |
| Model registry | `models/registry.json` — active `v2-ibm`, versions legacy/v2-ibm/india-salary |
| Frontend | `templates/index.html`, `static/app.js`, `static/history.js` — vanilla JS, IndexedDB history |
| E2E | `e2e/run_e2e.py` (20 checks), `e2e/profile_isolation.py` (11), `e2e/pg_compat.py` (14) |
| Unit/integration | `tests/` — 232 tests |
| Security docs | `docs/security/*` incl. Cloudflare runbook |
| Deployment config | `vercel.json` (serverless catch-all → `wsgi.py`), **no Dockerfile**, `gunicorn.conf.py` added Phase 6 |
| GitHub Actions | `.github/workflows/{ci,e2e,security}.yml` (Phase 6) |
| Deps | `requirements.txt` (prod, incl. `gunicorn==23.0.0`), `requirements-dev.txt` (test/scan tools) |
| Env template | `.env.example` — documented matrix, no real secrets |

## Working-tree inventory (git status, 48 entries)

- **Modified**: `app/main.py`, `db_models.py`-adjacent files, `templates/index.html`,
  `static/app.js`, `requirements*.txt`, `tests/*`, `models/registry.json`,
  `ml_results/*`, `.env.example`, `README.md`.
- **Untracked (source)**: `alembic.ini`, `db_models.py`, `migrations/`,
  `salary_utils.py`, `static/history.js`, `scripts/verify_artifacts.py`,
  `ml/artifact_signing.py`, `ml/phase3_audit.py`, `e2e/`, `gunicorn.conf.py`,
  `docs/`, `.github/`, new `tests/test_*.py`.
- **Untracked (data/artifacts)**: `models/SHA256SUMS`, `models/legacy_meta.json`,
  `models/india_candidate/{calibration.json,job_taxonomy.csv}`,
  `ml_results/phase3_*.json`.
- **Local-only, correctly ignored**: `.env`, `history.db`, `instance/`,
  `.venv/`, `__pycache__/`, `.DS_Store`, `.pytest_cache/`.
- **Secrets check**: `.env` is gitignored and untracked; no credentials found
  in tracked/untracked source. Gitleaks runs in CI (`security.yml`).
- **No deleted files.** No stray uploads, dumps, or venvs inside the repo tree
  beyond the ignored `.venv/`.

## Regression found & fixed during Phase 6

`models/registry.json` was briefly reverted by a `git checkout` during an
artifact-tamper test; it was restored from editor history and `SHA256SUMS`
regenerated (24 entries). A subsequent mass `MODELS_UNAVAILABLE` test failure
was traced to manifest/registry churn during that window, not a code defect;
after stabilization the suite returned to green. Three stale test assertions
expecting Alembic head `0002_tz_aware` were updated to `0003_window_end`
(new `rate_limits.window` → `window_end` migration added for PostgreSQL
reserved-word compatibility).

## Not present / pending

- No Dockerfile or docker-compose (documented as optional; gunicorn config
  provided instead).
- No production deployment of any kind — Vercel config exists but the
  architecture recommendation is a persistent WSGI host (see
  PRODUCTION_DEPLOYMENT_GUIDE.md).
- Manifest signature verification is implemented but **no signed release
  bundle has been produced** (no release key exists yet — by design).
