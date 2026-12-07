# 14 — Folder Structure Explanation

*Actual tree at `dcce3af`. Runtime = needed by the Flask app; Training = ML dev only; Testing = tests/QA; Deploy = platform config.*

```
EmployeeSalaryPrediction/
│
├── app/                              # RUNTIME — Flask package
│   ├── __init__.py                   #   lazy PEP 562 exports (`from app import X`)
│   ├── __main__.py                   #   `python -m app` dev server + `sweep` CLI
│   ├── main.py                       #   233-line composition root (factory+middleware)
│   ├── config.py                     #   constants, dotenv, logging, _validate_config
│   ├── errors.py                     #   _json_error
│   ├── registry.py                   #   model registry, manifest verify, load_all
│   ├── ratelimit.py                  #   DB fixed-window rate limiting
│   ├── security.py                   #   sessions, RBAC, CSRF, audit, org scoping
│   ├── schema.py                     #   schema bootstrap, alembic helpers, seed
│   ├── validation.py                 #   payload coercion/validation
│   ├── prediction.py                 #   _encode_row, _predict_row, _shap_explanation
│   ├── bulk.py                       #   general bulk pipeline
│   ├── bulk_india.py                 #   india bulk variant
│   ├── scenario.py                   #   _scenario_calc (Decimal arithmetic)
│   ├── export.py                     #   xlsx/csv export, _safe_cell
│   ├── jobs.py                       #   ephemeral job tokens
│   ├── maintenance.py                #   metrics, cleanup, job sweep
│   ├── db_models.py                  #   SQLAlchemy models + dialect helpers
│   ├── salary_utils.py               #   Decimal money/period/currency utils
│   └── routes/                       #   RUNTIME — blueprints
│       ├── __init__.py               #     register_blueprints(app)
│       ├── public.py                 #     /, predict, bulk_predict, model, analytics, health, ready
│       ├── auth.py                   #     auth, org members, admin, audit, metrics
│       └── bulk.py                   #     template/validate/process/jobs/scenario/export
│
├── ml/                               # MIXED — inference runtime + training dev
│   ├── __init__.py
│   ├── india_common.py               #   RUNTIME — shared inference/training contract
│   ├── india_infer.py                #   RUNTIME — production India inference
│   ├── artifact_signing.py           #   RUNTIME — Ed25519 sign/verify (called by registry)
│   ├── india_pipeline.py             #   TRAINING — India model trainer
│   ├── train_eval.py                 #   TRAINING — legacy/v2 trainer + eval
│   ├── datasets.py                   #   TRAINING — dataset loaders + quality
│   ├── synthetic_generator.py        #   TRAINING — synthetic data gen
│   └── phase3_audit.py               #   AUDIT — regenerates ml_results/phase3_*.json
│
├── models/                           # RUNTIME + DEPLOY — PROTECTED signed artifacts
│   ├── registry.json                 #   version registry (active: v2-ibm)
│   ├── SHA256SUMS / .sig / release.pub  # integrity chain (DO NOT MODIFY)
│   ├── *.pkl, legacy_meta.json       #   legacy version artifacts (root)
│   ├── v2/                           #   v2-ibm artifacts + meta.json (ACTIVE default)
│   └── india_candidate/              #   india-salary artifacts + meta/calibration/preprocess/taxonomy
│
├── data/                             # TRAINING + provenance
│   ├── raw/                          #   source CSVs (ibm, attrition, india benchmarks, labour, Salary_Data)
│   ├── processed/                    #   india_salary_clean/rejected, job_taxonomy (pipeline outputs)
│   └── synthetic/                    #   workforce_synthetic_50k.csv + generation_meta.json
│
├── ml_results/                       # MIXED — 1 runtime + 13 dev-evidence JSONs
│   ├── interval_validation.json      #   RUNTIME — read per-request by /api/model
│   └── phase3_*.json, metrics_*.json, dataset_quality.json,
│       india_model_comparison.json, source_provenance.json   # dev/audit evidence (tests read some)
│
├── migrations/                       # DEPLOY — Alembic
│   ├── env.py                        #   imports app.db_models only
│   ├── script.py.mako
│   └── versions/                     #   9383594ef845 → 0002_tz_aware → 0003_window_end (head)
│
├── templates/index.html              # RUNTIME — single-page UI
├── static/{app.js,history.js,salary_banner.jpg}  # RUNTIME — vanilla JS + IndexedDB + image
│
├── tests/                            # TESTING — pytest, 232 tests, flat + conftest.py
├── e2e/                              # TESTING/QA — run_e2e.py, profile_isolation.py,
│                                     #   pg_compat.py, bench_perf.py (+ report/ output, gitignored)
├── scripts/verify_artifacts.py       # DEPLOY/OPS — manifest+signature verifier (CI + manual)
├── research/Capstone Project.ipynb   # RESEARCH — original prototype notebook (historical)
│
├── docs/                             # DOCUMENTATION — subject-organized
│   ├── architecture/  backend/  deployment/  frontend/  ml/
│   ├── release/  salary/  security/            # canonical technical docs
│   ├── project-explanation/                  # ← this series (01-15)
│   ├── interview-preparation/                # ← interview docs (01-12)
│   └── frontend/screenshots/                 # E2E evidence PNGs
│
├── .github/workflows/                # CI/CD — ci.yml, e2e.yml, security.yml
│
├── wsgi.py                           # DEPLOY — WSGI entry (`wsgi:app`)
├── gunicorn.conf.py                  # DEPLOY — gunicorn config (preload_app, workers=3)
├── vercel.json                       # DEPLOY — Vercel serverless config
├── alembic.ini                       # DEPLOY — script_location=migrations
├── requirements.txt                  # DEPLOY — runtime deps (31 pinned)
├── requirements-dev.txt              # TESTING — dev deps
├── .env.example                      # DEPLOY — 29 ESPS_* vars documented
├── .gitignore  README.md
└── history.db                        # RUNTIME state (gitignored; /tmp on Vercel)
```

## Usage-time classification summary

- **Runtime (app boot/request):** all of `app/`, `ml/{india_common,india_infer,artifact_signing}.py`, `models/` (all signed files), `ml_results/interval_validation.json`, `templates/`, `static/`, `migrations/` (on boot via `_ensure_schema`), `wsgi.py`, `*.ini/json/txt` configs.
- **Training/dev only:** `ml/{india_pipeline,train_eval,datasets,synthetic_generator,phase3_audit}.py`, `data/` (read by trainers; `data/processed` also read by tests), most of `ml_results/`.
- **Testing/QA:** `tests/`, `e2e/`, `requirements-dev.txt`.
- **Deploy/ops:** `wsgi.py`, `gunicorn.conf.py`, `vercel.json`, `alembic.ini`, `requirements.txt`, `.env.example`, `scripts/verify_artifacts.py`, `.github/workflows/`.
- **Historical/research:** `research/`, `docs/` audit reports, `ml_results/phase3_*` evidence.
