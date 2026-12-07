# IP-12 — Quick Revision Notes (cheat sheet)

## One-line project description

"Full-stack Flask salary-prediction app with signed ML artifacts, three model versions, bulk HR workflows, scenario modelling, and a 232-test suite — deployed on Vercel."

## Architecture in one breath

`wsgi.py`→`app`→`create_app()`→middleware→3 blueprints (`public`/`auth`/`bulk`)→services (`prediction`/`bulk`/`scenario`/`export`/`jobs`/`maintenance`)→leaf modules (`config`/`registry`/`ratelimit`/`security`/`schema`/`validation`)→`ml.india_infer`/sklearn pkls→SQLAlchemy DB.

## Numbers to remember

- 2,619 → 233 lines (`main.py`)
- 18 app modules + 3 route blueprints + `routes/` = 22 files in `app/`
- 29 API routes + static
- 3 model versions: legacy, v2-ibm (active), india-salary
- 24 signed artifacts (SHA256+Ed25519)
- 232 pytest + 20 E2E + 11 isolation + 14 PG = 277 checks
- 8 DB tables (1 dead: `history`)
- 29 `ESPS_*` env vars
- Limits: 5MB file, 5k rows, 100 cols, 2k chars/cell, 64MB xlsx uncompressed, 30min job TTL
- Rate limits: API 300, predict 60, bulk 20, scenario 120, analytics 30 /min
- Session: 12h TTL, 120min idle, 5 login attempts→lockout

## Key files to cite

| Topic | File |
|---|---|
| Composition root | `app/main.py` |
| Model registry/verify | `app/registry.py` |
| Prediction | `app/prediction.py`, `ml/india_infer.py` |
| Bulk | `app/bulk.py`, `app/bulk_india.py`, `app/jobs.py` |
| Scenario | `app/scenario.py` |
| Export | `app/export.py` |
| Auth/security | `app/security.py`, `app/routes/auth.py` |
| Rate limit | `app/ratelimit.py` |
| Schema/migrations | `app/schema.py`, `app/db_models.py`, `migrations/` |
| Config/validation | `app/config.py`, `app/validation.py`, `app/errors.py` |
| Money math | `app/salary_utils.py` |
| India contract | `ml/india_common.py` |
| Signing | `ml/artifact_signing.py` |
| Frontend | `templates/index.html`, `static/app.js`, `static/history.js` |
| Tests | `tests/` (232), `e2e/` (45 checks) |
| Deploy | `wsgi.py`, `gunicorn.conf.py`, `vercel.json`, `alembic.ini` |

## Top 10 "wow" facts

1. SHA256+Ed25519 signed model artifacts, fail-closed before pickle load.
2. Three model versions switchable at runtime via env var (instant rollback).
3. Quantile regression + conformal calibration → honest p10–p90 salary intervals.
4. Capability-token anonymous bulk jobs (no account needed, 30-min TTL).
5. Decimal arithmetic for all payroll/scenario math (no float drift).
6. DB-backed sessions + org-scoped RBAC multi-tenancy.
7. Zip-bomb-guarded XLSX parsing + formula-injection-safe exports.
8. Modular monolith: 2,619→233-line composition root, verbatim-verified extraction.
9. Honest metrics — documents that legacy model is weak, IBM data is fictional.
10. Full pipeline: 232 unit + 20 E2E + 11 isolation + 14 PG-compat + security scans, all green.

## Tricky questions — 10-second answers

- **"Is the salary accurate?"** → "It's a benchmark estimate from demo datasets; the API returns a disclaimer. India model uses honest conformal intervals."
- **"Why does Vercel data disappear?"** → "`/tmp` ephemeral SQLite; set `ESPS_DATABASE_URL`→Postgres."
- **"Why can't you delete old models?"** → "Signed manifest fail-closed; pickle is RCE; rollback is a feature."
- **"Flask or FastAPI?"** → "Flask — server-rendered SPA, simple deploys, right-sized."
- **"Microservices?"** → "No — modular monolith is correct size; audit rejected it."
- **"How do you handle model drift?"** → "Proposed: distribution logging + periodic retrain/re-sign; manual today."
- **"Biggest technical challenge?"** → "Model supply-chain security + honest uncertainty quantification."
- **"What would you change?"** → "Persistent demo DB, self-host CDN deps, coverage gate, wire/drop dead `history` table."
- **"How is auth secured?"** → "werkzeug hash, DB sessions (sha256 token), CSRF tokens, RBAC+org scoping, rate limits, lockout."
- **"How do you test ML correctness?"** → "Metric-artifact assertions in `test_ml_reliability`, dataset sha256 checks, interval-ordering tests, PG-compat suite."

## If you forget everything else

Remember: **signed artifacts, three model versions, honest intervals, capability-token bulk, Decimal payroll math, fail-closed validation, modular monolith, full test pyramid.**
