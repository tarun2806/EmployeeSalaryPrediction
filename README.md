# Employee Salary Prediction System

**[🚀 Live Demo](https://employeesalaryprediction-delta.vercel.app/)** — a
separate Vercel deployment of this project pinned to the `india-salary`
model. Note: this repo's registry default is `v2-ibm`; the demo's model is
determined by *its* deployment env (`ESPS_MODEL_VERSION`), not by this
repository's `registry.json`. The demo's uptime/config is owned and
operated outside this repo and is not independently verified here.

A multi-model HR decision-support web app: individual salary benchmarks,
company-wide **bulk salary planning**, and **increment-scenario** modelling —
with a versioned model registry, strong public-API security, and a
privacy-preserving browser-local history.

## Features

- **Individual Prediction** — salary estimate + interval for one employee
  (period-aware display: monthly/annual, dataset currency).
- **Bulk Salary Planning** — 5-step workflow: template download → upload
  (CSV/XLSX, ≤5,000 rows) → validate → process → scenario → export.
- **Increment Scenarios** — what-if raise modelling per department/employee.
- **Prediction History** — browser-local only (IndexedDB); private per
  visitor, never stored server-side; works without JavaScript via an
  in-memory fallback.
- **Model Transparency** — active version, dataset, interval methodology,
  limitations shown in-app; artifacts checksum-verified at load.

## Models (versioned registry — `models/registry.json`)

| Version | Kind | Notes |
|---|---|---|
| `legacy` | attrition risk + salary | original synthetic-data baseline (demo) |
| `v2-ibm` | attrition risk + salary | IBM HR Analytics sample (active default) |
| `india-salary` | salary only (annual INR) | Indian job-market quantile model |

Switch with `ESPS_MODEL_VERSION` or the registry `active` field. Every
artifact is covered by `models/SHA256SUMS` (fail-closed verification;
optional Ed25519 detached signature — see
`docs/release/MODEL_ARTIFACT_SIGNING.md`).

## Tech stack

- **Backend:** Flask 3.1, Flask-SQLAlchemy, Alembic migrations
  (SQLite dev / PostgreSQL prod), gunicorn (`gunicorn.conf.py`)
- **ML:** scikit-learn, joblib, pandas, NumPy, SHAP (attrition explanations)
- **Frontend:** server-rendered Jinja + vanilla JS (no framework),
  TailwindCSS CDN, Chart.js, IndexedDB history
- **Security:** anonymous public APIs with token-gated ephemeral bulk jobs,
  atomic DB rate limiting, admin auth + RBAC + CSRF, upload/zip-bomb guards,
  CSP/security headers, model artifact integrity
- **Testing:** pytest (232 tests), Playwright E2E (20 checks),
  IndexedDB isolation (11), PostgreSQL 16 compat harness (14)
- **CI:** GitHub Actions — backend+Postgres tests, Playwright, Bandit,
  pip-audit, Gitleaks, artifact verification

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env          # fill in secrets
python -m app                 # dev server on 127.0.0.1:5000
python -m app sweep           # one-shot bounded cleanup (scheduler target)
```

Production: see `docs/release/PRODUCTION_DEPLOYMENT_GUIDE.md` — persistent
WSGI host (gunicorn) + PostgreSQL is the recommended target; `vercel.json`
exists for serverless/demo deployments with documented limitations
(ephemeral `/tmp` SQLite, per-instance model warmup). The live demo link
above points at such a serverless deployment — its availability is not
guaranteed by this repository.

## Repository layout

```
app/main.py wsgi.py gunicorn.conf.py alembic.ini
ml/            training, evaluation, inference, pipelines, signing
models/        versioned artifacts + registry.json + SHA256SUMS
migrations/    Alembic revisions (head: 0003_window_end)
data/          raw / processed / synthetic datasets
templates/ static/   Jinja UI + vanilla JS/CSS/assets
tests/         pytest suite (232)
e2e/           Playwright suites + pg_compat + benchmarks
scripts/       verify_artifacts.py
docs/          salary, ml, backend, frontend, release, security/,
             architecture/, deployment/
.github/       CI/CD workflows
```

## Documentation

- Architecture: `docs/architecture/` (canonical architecture, model registry,
  divergence audit, integration decisions, folder structure)
- Security: `docs/security/`
- Database: `docs/backend/`
- Release/deployment: `docs/release/` + `docs/deployment/`
- Subject docs: `docs/salary/` (correctness rules), `docs/ml/` (model reliability),
  `docs/backend/` (DB/API infra), `docs/frontend/` (UX), `docs/release/` (CI/CD, deploy, ops)
- **Complete reference + interview prep:** `docs/DOCUMENTATION_INDEX.md` —
  `docs/project-explanation/` (15 source-verified docs) and
  `docs/interview-preparation/` (12 Q&A docs, 100+ questions)
