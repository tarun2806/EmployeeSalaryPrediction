# Final Folder Structure

```
EmployeeSalaryPrediction/
├── app/                     # Flask application package
│   ├── __init__.py          #   public API re-exports (lazy — see note below)
│   ├── __main__.py          #   `python -m app` dev server + `sweep` CLI
│   ├── main.py              #   Flask app: create_app() factory + all routes
│   ├── db_models.py         #   SQLAlchemy models + engine/dialect helpers
│   └── salary_utils.py      #   Decimal salary/period utilities
├── wsgi.py                 # WSGI entry point (gunicorn target)
├── gunicorn.conf.py        # production server config (env-tunable)
├── alembic.ini             # Alembic configuration
├── requirements.txt        # production deps (incl. gunicorn, psycopg)
├── requirements-dev.txt    # test/scan deps (pytest, bandit, pip-audit)
├── vercel.json             # serverless/demo deploy config (non-prod target)
├── .env.example            # env template — placeholders only
├── .gitignore              # secrets, DBs, caches, venvs
├── README.md               # canonical product overview
├── research/
│   └── Capstone Project.ipynb  # original prototype notebook (kept per owner)
│
├── ml/                     # ML code
│   ├── train_eval.py       #   candidate model training/eval (train-only preprocessing)
│   ├── india_pipeline.py   #   India dataset → features → quantile models
│   ├── india_infer.py      #   India inference (loads candidate artifacts)
│   ├── datasets.py         #   dataset loaders/registry for training
│   ├── synthetic_generator.py
│   ├── phase3_audit.py     #   audit/evidence generator → ml_results/
│   └── artifact_signing.py #   Ed25519 sign/verify (openssl, no new deps)
│
├── models/                 # versioned model artifacts
│   ├── registry.json       #   active version + per-version metadata
│   ├── SHA256SUMS          #   integrity manifest (24 artifacts)
│   ├── legacy_meta.json    #   legacy version metadata
│   ├── *.pkl, *.json       #   legacy (root) artifacts
│   ├── v2/                 #   v2-ibm artifacts + meta.json
│   └── india_candidate/    #   india-salary artifacts + meta/calibration
│
├── migrations/             # Alembic
│   ├── env.py, script.py.mako
│   └── versions/           #   9383594ef845 baseline, 0002_tz_aware,
│                           #   0003_window_end (head)
│
├── data/                   # datasets (tracked; needed for reproducibility)
│   ├── raw/                #   source CSVs (incl. Salary_Data.csv, 30-row demo)
│   ├── processed/          #   cleaned outputs
│   └── synthetic/          #   generated workforce data + meta
│
├── templates/index.html    # single-page UI (Jinja)
├── static/
│   ├── app.js           # vanilla JS app logic
│   ├── history.js          # IndexedDB history store
│   └── salary_banner.jpg
│
├── tests/                  # pytest — 232 tests, flat layout (conftest.py)
├── e2e/                    # Playwright + harnesses
│   ├── run_e2e.py       #   20-check browser suite
│   ├── profile_isolation.py#   IndexedDB two-profile isolation (11)
│   ├── pg_compat.py        #   real PostgreSQL 16 checks (14)
│   └── bench_perf.py     #   perf/capacity benchmark
├── scripts/
│   └── verify_artifacts.py # manifest (+signature) verifier for CI
├── ml_results/             # training/audit evidence JSON (tracked)
├── docs/
│   ├── architecture/       # canonical arch, registry, divergence audit,
│   │                       #   integration decisions, folder structure
│   ├── deployment/         # release status, post-push verification,
│   │                       #   known limitations
│   ├── security/           # security architecture/runbooks
│   ├── salary/ ml/ backend/ frontend/ release/  # subject docs:
│   │                       #   audit/test/issue reports + frontend screenshots
│   └── PROJECT_KNOWLEDGE.md# (on main only — rejected, see audit)
└── .github/workflows/      # ci.yml, e2e.yml, security.yml
```

## Restructuring decisions

- **No package rewrite.** `app/main.py` stays a single module — splitting it was
  judged higher-risk than benefit (2,600 lines, heavily cross-referenced).
  `wsgi.py` added as the stable server entry point instead.
- **`app/` is a real package** (`app.py` → `app/main.py`, `db_models.py` →
  `app/db_models.py`, `salary_utils.py` → `app/salary_utils.py`).
  `app/__init__.py` re-exports the public API **lazily** (PEP 562): importing
  `app.db_models` (as `migrations/env.py` does) must not instantiate the Flask
  app, because `app.main` runs Alembic migrations at import time and a nested
  `alembic upgrade` corrupts `alembic.context`'s module proxies. `python -m app`
  replaces `python app.py` (dev server + `sweep` CLI preserved in `__main__.py`).
- **Tests stay flat** in `tests/` — pytest discovery and shared `conftest.py`
  fixtures make subfolder moves risky for zero functional gain.
- **Docs consolidated by topic**, not by moving historical phase reports —
  `docs/architecture/` + `docs/deployment/` hold the new canonical docs;
  phase dirs preserve audit evidence (including screenshots).
- **Data already separated** raw/processed/synthetic; all tracked datasets
  are required for reproducible training/audit — none removed.
- **Model artifacts already versioned** under `models/`; no moves needed —
  every reference (registry, manifest, inference, tests, CI) verified.
