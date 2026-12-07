# Final Folder Structure

```
EmployeeSalaryPrediction/
├── app.py                  # Flask app: create_app() factory + all routes
├── wsgi.py                 # WSGI entry point (gunicorn target)
├── gunicorn.conf.py        # production server config (env-tunable)
├── alembic.ini             # Alembic configuration
├── db_models.py            # SQLAlchemy models
├── salary_utils.py         # Decimal salary/period utilities
├── requirements.txt        # production deps (incl. gunicorn, psycopg)
├── requirements-dev.txt    # test/scan deps (pytest, bandit, pip-audit)
├── vercel.json             # serverless/demo deploy config (non-prod target)
├── .env.example            # env template — placeholders only
├── .gitignore              # secrets, DBs, caches, venvs
├── README.md               # canonical product overview
├── Capstone Project.ipynb  # original prototype notebook (kept per owner)
├── Salary_Data.csv         # 30-row demo dataset (audit reference)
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
│   ├── raw/                #   source CSVs
│   ├── processed/          #   cleaned outputs
│   └── synthetic/          #   generated workforce data + meta
│
├── templates/index.html    # single-page UI (Jinja)
├── static/
│   ├── script.js           # vanilla JS app logic
│   ├── history.js          # IndexedDB history store
│   └── salary_banner.jpg
│
├── tests/                  # pytest — 232 tests, flat layout (conftest.py)
├── e2e/                    # Playwright + harnesses
│   ├── run_phase5.py       #   20-check browser suite
│   ├── profile_isolation.py#   IndexedDB two-profile isolation (11)
│   ├── pg_compat.py        #   real PostgreSQL 16 checks (14)
│   └── bench_phase6.py     #   perf/capacity benchmark
├── scripts/
│   └── verify_artifacts.py # manifest (+signature) verifier for CI
├── ml_results/             # training/audit evidence JSON (tracked)
├── docs/
│   ├── architecture/       # canonical arch, registry, divergence audit,
│   │                       #   integration decisions, folder structure
│   ├── deployment/         # release status, post-push verification,
│   │                       #   known limitations
│   ├── security/           # security architecture/runbooks
│   ├── phase-2 … phase-6/  # per-phase audit/test/issue reports + screenshots
│   └── PROJECT_KNOWLEDGE.md# (on main only — rejected, see audit)
└── .github/workflows/      # ci.yml, e2e.yml, security.yml
```

## Restructuring decisions

- **No package rewrite.** `app.py` stays a single module — splitting it was
  judged higher-risk than benefit (2,600 lines, heavily cross-referenced).
  `wsgi.py` added as the stable server entry point instead.
- **Tests stay flat** in `tests/` — pytest discovery and shared `conftest.py`
  fixtures make subfolder moves risky for zero functional gain.
- **Docs consolidated by topic**, not by moving historical phase reports —
  `docs/architecture/` + `docs/deployment/` hold the new canonical docs;
  phase dirs preserve audit evidence (including screenshots).
- **Data already separated** raw/processed/synthetic; all tracked datasets
  are required for reproducible training/audit — none removed.
- **Model artifacts already versioned** under `models/`; no moves needed —
  every reference (registry, manifest, inference, tests, CI) verified.
