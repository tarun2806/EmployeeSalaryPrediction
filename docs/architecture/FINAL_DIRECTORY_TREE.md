# Final Directory Tree

Post-refactor repository layout (generated from the working tree; ignored
local-only paths omitted).

```
EmployeeSalaryPrediction/
├── app/                          # Flask application package
│   ├── __init__.py               #   public API, lazy re-exports (PEP 562)
│   ├── __main__.py               #   `python -m app` dev server + `sweep` CLI
│   ├── main.py                   #   create_app() factory, routes, bulk pipeline,
│   │                             #   admin APIs, rate limiting, cleanup
│   ├── db_models.py              #   SQLAlchemy models, engine/dialect helpers
│   └── salary_utils.py           #   Decimal money/period/currency utilities
│
├── ml/                           # ML code (training, inference, signing)
│   ├── artifact_signing.py       #   Ed25519 sign/verify via openssl
│   ├── datasets.py, india_infer.py, india_pipeline.py
│   ├── phase3_audit.py, synthetic_generator.py, train_eval.py
│
├── models/                       # versioned artifacts + integrity
│   ├── registry.json             #   active version = v2-ibm
│   ├── SHA256SUMS(.sig), release.pub
│   ├── *.pkl / *.json            #   legacy artifacts
│   ├── v2/                       #   v2-ibm artifacts + meta.json
│   └── india_candidate/          #   india-salary artifacts + meta/calibration
│
├── migrations/                   # Alembic (head: 0003_window_end)
│   ├── env.py                    #   imports app.db_models (never app.main)
│   ├── script.py.mako
│   └── versions/                 #   9383594ef845, 0002_tz_aware, 0003_window_end
│
├── data/                         # datasets (tracked for reproducibility)
│   ├── raw/                      #   source CSVs incl. Salary_Data.csv (30-row demo)
│   ├── processed/                #   cleaned outputs
│   └── synthetic/                #   generated workforce data + meta
│
├── templates/index.html          # single-page UI (Jinja)
├── static/                       # app.js, history.js (IndexedDB), salary_banner.jpg
├── research/Capstone Project.ipynb  # original prototype notebook (outputs kept)
│
├── tests/                        # pytest — 232 tests, flat layout + conftest.py
├── e2e/                          # run_e2e.py, profile_isolation.py,
│                                 #   pg_compat.py, bench_perf.py
├── scripts/verify_artifacts.py   # manifest + signature verifier (CI + local)
├── ml_results/                   # training/audit evidence JSON (tracked)
├── docs/                         # architecture, deployment, security,
│                                 #   salary/ml/backend/frontend/release
├── .github/workflows/            # ci.yml, e2e.yml, security.yml
│
├── wsgi.py                       # `wsgi:app` — gunicorn/Vercel entry point
├── gunicorn.conf.py              # production server config (env-tunable)
├── alembic.ini                   # Alembic CLI config
├── requirements.txt / requirements-dev.txt
├── vercel.json                   # demo deploy → wsgi.py (non-prod target)
├── .env.example                  # env template — placeholders only
├── .gitignore                    # secrets, DBs, caches, venvs
└── README.md                     # canonical product overview
```

## Intentionally at root

| Path | Why |
|---|---|
| `wsgi.py`, `gunicorn.conf.py` | Deployment entry points referenced by gunicorn/Vercel/CI |
| `alembic.ini` | Standard Alembic CLI discovery location |
| `requirements*.txt`, `.env.example`, `.gitignore`, `README.md`, `vercel.json` | Standard repo metadata/config |
| `ml_results/` | Referenced by `app/main.py` audit endpoints and tests; moving is cosmetic churn |
| `history.db`, `instance/`, `.env`, `.venv/`, caches | Local-only runtime/secret files — gitignored, never committed |

## Local-only (untracked, preserved on disk)

`.env` (real secrets), `history.db`, `instance/` (Flask instance dir),
`.venv/`, `__pycache__/`, `.pytest_cache/` — all covered by `.gitignore`.
