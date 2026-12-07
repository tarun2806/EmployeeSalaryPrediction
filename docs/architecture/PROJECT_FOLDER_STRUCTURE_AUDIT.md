# Project Folder Structure Audit

**Baseline:** post-Phase-4 working tree (Option B decomposition complete, uncommitted).
**Commit context:** `main` @ `49f786b` + Phase 1–4 refactor changes in working tree.
**Mode:** READ-ONLY audit. No files moved, renamed, deleted or modified except this report.

Labels used throughout: **[VERIFIED]** = confirmed by source inspection · **[REC]** = recommendation · **[ASSUMPTION]** · **[OPEN]** = unresolved question.

---

## 1. Complete Repository Inventory

194 tracked files + 19 untracked Phase 1–4 files. Full listing verified via `git ls-files`.

### Root (11 entries, 9 tracked)

| Path | Type | Runtime? | Verdict |
|---|---|---|---|
| `README.md` | docs | — | Keep at root (platform convention) |
| `.gitignore` | config | — | Keep |
| `.env.example` | config template | — | Keep at root (discoverability) |
| `.env` | secrets (untracked) | yes | Keep local-only, gitignored |
| `requirements.txt` | deps (runtime) | yes | Keep at root (pip/CI convention) |
| `requirements-dev.txt` | deps (dev) | no | Keep at root |
| `wsgi.py` | **entry point** | yes | Keep — `wsgi:app` contract |
| `gunicorn.conf.py` | deployment config | yes | Keep at root (gunicorn `-c` convention) |
| `vercel.json` | deployment config | yes | Keep at root (Vercel platform requirement) |
| `alembic.ini` | migration config | yes | Keep at root (`script_location = migrations` is relative) |
| `history.db` | runtime SQLite DB (untracked, `*.db` ignored) | yes | Keep — `db_models.database_uri()` anchors `BASE_DIR / "history.db"` |

### `app/` — 19 files (5 tracked + 14 new untracked)

All Flask application code. Post-Phase-4 layout:

```
app/
  __init__.py      lazy PEP 562 exports (load-bearing for Alembic + `from app import …`)
  __main__.py      `python -m app` dev server + `sweep` CLI
  main.py          233-line composition root (factory + 7 middleware + blueprint registration)
  config.py        constants, dotenv, logging, _validate_config        [Phase 1]
  errors.py        _json_error                                          [Phase 1]
  registry.py      model registry, manifest verify, load_all            [Phase 1]
  ratelimit.py     rate limiting                                        [Phase 1]
  security.py      audit, sessions, RBAC, CSRF                          [Phase 1]
  schema.py        schema bootstrap, Alembic helpers, seed              [Phase 1]
  validation.py    payload coercion/validation                           [Phase 1]
  prediction.py    _encode_row, _predict_row, _shap_explanation         [Phase 2]
  bulk.py          general bulk pipeline                                [Phase 2]
  bulk_india.py    India bulk pipeline                                   [Phase 2]
  scenario.py      _scenario_calc                                        [Phase 2]
  export.py        xlsx/csv export                                       [Phase 2]
  jobs.py          ephemeral job tokens                                  [Phase 2]
  maintenance.py   cleanup, metrics, job sweep                           [Phase 2]
  routes/          public.py, auth.py, bulk.py, __init__.py              [Phase 3]
  db_models.py     SQLAlchemy models, engine/dialect helpers
  salary_utils.py  Decimal money/period/currency utilities
```

**[VERIFIED]** Cohesive, correctly layered. No reorganization needed.

### `ml/` — 9 files

```
ml/
  __init__.py
  india_common.py        shared inference/training contract   [Phase 4, NEW]
  india_infer.py         PRODUCTION inference (imported by app/)
  artifact_signing.py    Ed25519 sign/verify (imported by app/registry.py)
  india_pipeline.py      India model TRAINING (dev-only)
  train_eval.py          legacy/v2 training + eval (dev-only)
  datasets.py            dataset loaders + quality reports (dev-only)
  synthetic_generator.py synthetic data generation (dev-only)
  phase3_audit.py        audit/evidence generator (dev-only)
```

**[VERIFIED]** Mixed runtime/dev boundary inside one package — but every consumer imports via `from ml import X` / `import ml.X`, so a subpackage split is possible but costly. See §5.

### `models/` — 27 files — PROTECTED

```
models/
  registry.json            active-version registry (app reads at runtime)
  SHA256SUMS / .sig / release.pub   integrity chain (DO NOT TOUCH)
  legacy artifacts: sal_model.pkl, sal_scaler.pkl, le_*.pkl, attr_*.pkl, legacy_meta.json
  v2/                       v2-ibm artifacts + meta.json
  india_candidate/          salary_q10/q50/q90.pkl, calibration.json, meta.json,
                            preprocess.json, job_taxonomy.csv
```

**[VERIFIED]** All 24 artifacts signature-verified. `registry.json` `dir` fields are repo-relative (`"v2"`, `"india_candidate"`, `"."`); `app/registry.py` resolves `BASE_DIR / v["dir"]`. **Any physical move of `models/` breaks artifact loading AND invalidates the manifest's implicit path assumptions** — the SHA256SUMS paths are relative to `models/`, so moving the *directory* is technically OK for checksums but breaks `MODELS_PATH` consumers, tests, CI (`verify_artifacts.py models`), and docs. **Recommendation: do not move.**

### `data/` — 10 files

```
data/
  raw/         Salary_Data.csv (30-row demo), employee_attrition_data.csv (1k×11 synthetic),
               ibm_hr_attrition.csv (1470×35 IBM), india_salary_benchmarks_2026_sample.csv,
               labour_bureau_wages.csv
  processed/   india_salary_clean.csv, india_salary_rejected.csv, job_taxonomy.csv
  synthetic/   workforce_synthetic_50k.csv + generation_meta.json
```

**[VERIFIED]** Duplicate audit: `employee_attrition_data.csv` (1,000×11, md5 `bfc7…`) and `ibm_hr_attrition.csv` (1,470×35, md5 `f82d…`) are **distinct datasets** — different shape, different provenance (synthetic demo vs IBM Watson sample). Both consumed: `ml/datasets.py` uses both; `ml/india_pipeline.py` uses attrition + benchmarks + labour_bureau. `processed/` outputs are regenerated by `india_pipeline` but `india_infer` reads `job_taxonomy.csv` via `india_candidate/` artifact copy — the `data/processed` copies are pipeline outputs, tracked for provenance. **Keep all; no duplicates found.**

### `ml_results/` — 14 files

```
dataset_quality.json, india_model_comparison.json, interval_validation.json,
metrics_ibm.json, metrics_synthetic.json, phase3_*.json (7 files), source_provenance.json
```

**[VERIFIED] MIXED PURPOSE — the one genuine organizational defect found:**
- `interval_validation.json` is **runtime-required**: `app/routes/public.py:221` reads it per `/api/model` request. Tests also read it (`test_india_infer.py`).
- The other 13 JSONs are **dev/training evidence** referenced only by `tests/test_ml_reliability.py` and `ml/phase3_audit.py`.

### `templates/` + `static/` — 4 files

```
templates/index.html     single-page UI
templates/… (1 file only)
static/app.js, history.js, salary_banner.jpg
```

**[VERIFIED]** `create_app` sets `template_folder=BASE_DIR/"templates"`, `static_folder=BASE_DIR/"static"`. Moving requires code change; benefit nil. **Keep.**

### `migrations/` — 5 files

`env.py` (imports `app.db_models` only — deliberately NOT `app.main`), `script.py.mako`, `versions/{9383594ef845, 0002_tz_aware_timestamps, 0003_window_end}.py`. Head: `0003_window_end`. **Keep — Alembic discovery anchored by `alembic.ini`.**

### `tests/` — 15 files, flat

`conftest.py` + 14 test modules covering unit/integration/security/bulk/india/models/history-RBAC. **[VERIFIED]** All patch targets now resolve on owning modules. Flat layout is idiomatic pytest; no subpackage needed at this size. **Keep.**

### `e2e/` — 4 files — MIXED PURPOSE

```
e2e/run_e2e.py          Playwright browser E2E (20 checks) — CI: e2e.yml
e2e/profile_isolation.py multi-profile isolation        — CI: e2e.yml
e2e/pg_compat.py        PostgreSQL compatibility (14)    — CI: ci.yml
e2e/bench_perf.py       performance benchmark           — manual only
```

**[VERIFIED]** Only 2 of 4 are browser E2E. `pg_compat`/`bench_perf` are QA/ops scripts. `e2e/report/` is the Playwright output dir (gitignored artifact path in e2e.yml).

### `scripts/` — 1 file

`scripts/verify_artifacts.py` — manifest+signature verifier. Used by `ci.yml`, `security.yml`, and documented for operators. **Keep.**

### `research/` — 1 file

`research/Capstone Project.ipynb` (352 KB, original prototype notebook, outputs kept). **[VERIFIED]** No path-dependent code imports it; historical evidence. Keep.

### `docs/` — 88 files — LARGEST DIRECTORY

Subject-organized already: `architecture/` (10), `backend/` (12), `deployment/` (3), `frontend/` (12 + 11 screenshots), `ml/` (10), `release/` (15), `salary/` (6), `security/` (8) + root-level `SOURCE_ARCHITECTURE_AUDIT.md`, `PROJECT_FOLDER_STRUCTURE_AUDIT.md` (this file, in `architecture/`).

**[VERIFIED] Recurring pattern:** every subject dir has `AUDIT.md`, several have `REMAINING_ISSUES.md` and `TEST_REPORT.md` — these are **historical phase evidence**, not duplicates. Relative-link scan found essentially no inter-doc relative links (docs are self-contained prose), so reorganization risk is low *but* value is also low.

### `.github/workflows/` — 3 files

`ci.yml`, `e2e.yml`, `security.yml`. **[VERIFIED] Hardcoded paths:** `scripts/verify_artifacts.py models`, `python -m pytest tests/`, `python e2e/run_e2e.py`, `python e2e/profile_isolation.py`, `python e2e/pg_compat.py`, `bandit -r app/ ml/ scripts/`, `pip-audit -r requirements.txt`, artifact upload `e2e/report/`.

### Hidden/untracked runtime artifacts

`__pycache__/` (ignored), `.pytest_cache/` (ignored), `instance/history.db` (ignored via `instance/`; **[OPEN]** appears stale — `db_models` now anchors `BASE_DIR/"history.db"`, not `instance/`), `.venv/` (ignored), `.env` (ignored).

---

## 2. Root Directory Audit — VERDICT: ALREADY CLEAN

Every tracked root file is a **genuine platform entry point or industry-standard config location**:

- `wsgi.py`, `gunicorn.conf.py`, `vercel.json`, `alembic.ini`, `requirements*.txt`, `.env.example`, `README.md`, `.gitignore` — all correctly placed; moving any of them breaks platform conventions or tooling discovery.
- `history.db` is untracked runtime state correctly gitignored.

**[REC] No root file should move.** The root has 9 tracked entries + 2 dirs of runtime state — this is a clean root by any standard. The prompt's concern about root clutter does not apply to the current state (the earlier refactor already produced this).

---

## 3. Current Folder-Organization Problems (verified, ranked)

| # | Problem | Severity | Evidence |
|---|---|---|---|
| 1 | `ml_results/` mixes **runtime-required** JSON (`interval_validation.json`, read per-request by `/api/model`) with 13 dev-evidence JSONs | Medium | `app/routes/public.py:221` vs `tests/test_ml_reliability.py` |
| 2 | `e2e/` mixes browser E2E (2 files) with DB-compat and perf scripts (2 files) | Low | §1 e2e listing; CI split across ci.yml/e2e.yml |
| 3 | `ml/` mixes production inference (`india_infer`, `india_common`, `artifact_signing` — imported by `app/`) with dev-only training/audit (`india_pipeline`, `train_eval`, `datasets`, `synthetic_generator`, `phase3_audit`) | Low | import graph §5 |
| 4 | `docs/` volume: 88 files; per-subject `AUDIT.md`/`REMAINING_ISSUES.md`/`TEST_REPORT.md` triplication | Low (cosmetic) | §1 docs listing |
| 5 | `scripts/` has a single file — borderline whether the dir earns its place | Cosmetic | 1 file |
| 6 | `instance/history.db` appears to be a stale leftover (app now uses root `history.db`) | Cosmetic | `db_models.py:47` |

**Non-problems verified:** no duplicate datasets, no duplicate docs (same-name files in different subject dirs cover different scopes), no build outputs tracked, no cache files tracked, no unreferenced assets found.

---

## 4. Duplicate / Generated File Report

| Finding | Classification | Action |
|---|---|---|
| `data/raw/employee_attrition_data.csv` vs `ibm_hr_attrition.csv` | **NOT duplicates** — different shape/provenance, both consumed | Keep both |
| `docs/*/AUDIT.md`, `REMAINING_ISSUES.md`, `TEST_REPORT.md` (same names, different dirs) | Historical phase evidence per subject | Keep — do not consolidate |
| `ml_results/phase3_*.json` (7 files) | Generated audit outputs, referenced by tests | Keep (tests depend) |
| `docs/frontend/screenshots/*.png` (11) | Generated E2E screenshots, referenced by frontend docs | Keep (docs evidence) |
| `history.db`, `instance/history.db`, `__pycache__/` | Runtime/cache, all gitignored | Keep local; `instance/` candidate for local cleanup only (untracked, no repo action) |
| `e2e/report/` | Playwright output, CI artifact upload | Gitignored; keep |
| Old `app.py` root module | **Does not exist** (removed in earlier refactor) | N/A |

**No file is a deletion candidate at the repo level.** `instance/history.db` is local-only clutter, not a tracked file.

---

## 5. Path & Dependency Impact Audit

### Hard path anchors (verified)

| Anchor | Location | Consequence of moving target |
|---|---|---|
| `BASE_DIR = Path(__file__).resolve().parent.parent` | `app/config.py:15`, `ml/india_common.py:16`, `ml/india_infer.py:17`, `ml/datasets.py:16`, `ml/train_eval.py:38`, `ml/phase3_audit.py:24`, `ml/synthetic_generator.py:13` | All asset paths derive from repo root |
| `MODELS_PATH = BASE_DIR/"models"` | `app/config.py:16` | `models/` move breaks registry + manifest verify + tests + CI |
| `Flask(template_folder=BASE_DIR/"templates", static_folder=BASE_DIR/"static")` | `app/main.py:97-98` | templates/static move needs code edit |
| `BASE_DIR/"ml_results"/"interval_validation.json"` | `app/routes/public.py:221` | ml_results move needs code edit; file itself must stay at that relative path |
| `BASE_DIR/"history.db"` | `app/db_models.py:47` | DB path anchored to root |
| `data/{raw,processed,synthetic}` | `ml/datasets.py`, `ml/india_common.py`, `ml/india_pipeline.py`, `ml/train_eval.py`, `ml/synthetic_generator.py` | data/ move needs edits in 5 ml modules |
| `alembic.ini: script_location = migrations` | root | migrations/ move needs alembic.ini edit |
| `sys.path.insert(parent.parent)` | `migrations/env.py`, `scripts/verify_artifacts.py` | assumes repo-root layout |
| CI hardcoded paths | 3 workflows | any e2e/scripts/tests move needs workflow edits |

### Import graph (verified, acyclic)

```
app/*  ──imports──▶  ml.india_infer, ml.artifact_signing   (lazy, inside functions)
ml.india_infer ──▶ ml.india_common                        (Phase 4 boundary)
ml.india_pipeline ──▶ ml.india_common                     (dev only)
ml.phase3_audit ──▶ ml.india_pipeline, ml.india_infer     (dev only)
tests ──▶ app.*, ml.* (all modules)
e2e/* ──▶ app.db_models (pg_compat, bench_perf)
scripts/verify_artifacts.py ──▶ ml.artifact_signing (sys.path bootstrap)
```

No module imports `app.main` (Alembic-safe by design). `ml/` dev modules never imported by `app/` at runtime — confirmed: `india_infer` sys.modules check shows no `india_pipeline`.

---

## 6. Target Directory Tree — RECOMMENDATION

**[REC] The current tree is already the correct target tree.** The post-refactor layout matches industry convention. The audit's honest conclusion: this repository needs **documentation-level clarification, not physical reorganization**. Proposed final tree = current tree, with two optional micro-adjustments:

```
EmployeeSalaryPrediction/
├── app/                  # Flask app package (composition root + 18 modules + routes/)
├── ml/                   # ML code — inference (runtime) + training/audit (dev)
├── models/               # PROTECTED: artifacts, registry, SHA256SUMS, sig, release.pub
├── data/                 # raw/ processed/ synthetic/ datasets
├── ml_results/           # runtime: interval_validation.json + dev evidence JSONs
├── migrations/           # Alembic (head 0003_window_end)
├── templates/            # Jinja UI (1 file)
├── static/               # app.js, history.js, banner
├── tests/                # pytest, 232 tests
├── e2e/                  # browser E2E + profile isolation + pg_compat + bench_perf
├── scripts/              # verify_artifacts.py
├── research/             # Capstone Project.ipynb
├── docs/                 # architecture/ backend/ deployment/ frontend/ ml/
│                         #   release/ salary/ security/ + audit reports
├── .github/workflows/    # ci.yml, e2e.yml, security.yml
├── wsgi.py               # WSGI entry (gunicorn/vercel)
├── gunicorn.conf.py      # gunicorn config
├── vercel.json           # Vercel config
├── alembic.ini           # Alembic config
├── requirements.txt      # runtime deps
├── requirements-dev.txt  # dev deps
├── .env.example          # env template
├── .gitignore
└── README.md
```

### Optional micro-adjustments (choose per approval)

**Option A — zero moves (recommended).** Add only `ml_results/README.md` and `e2e/README.md` explaining which files are runtime vs dev. Zero risk, zero reference updates.

**Option B — minimal physical moves (if you want visible reorganization):**

| Move | New path | References to update | Risk |
|---|---|---|---|
| `e2e/pg_compat.py`, `e2e/bench_perf.py` | `scripts/qa/` or keep in `e2e/` | ci.yml (`e2e/pg_compat.py`), docs references | Low — 1 CI line + docs |
| `ml_results/` dev JSONs (13 files, keep `interval_validation.json` at root of dir) | `ml_results/evidence/` | `tests/test_ml_reliability.py` (4 paths), `ml/phase3_audit.py` RESULTS writes, docs | Medium — test+script path updates; runtime file stays |
| `research/Capstone Project.ipynb` | `docs/research/` or keep | none (no code refs) | Trivial |

**Explicitly NOT recommended:**
- Moving `models/`, `data/`, `templates/`, `static/`, `ml_results/` (root), `migrations/` — all runtime-anchored; cost >> benefit.
- Splitting `ml/` into `ml/inference` + `ml/training` subpackages — breaks `from ml import india_infer`-style imports across app/, tests/, e2e/; the flat package is cohesive and the boundary is already enforced (Phase 4).
- Splitting `tests/` into subdirs — flat pytest layout is idiomatic; conftest already centralizes fixtures.
- src-layout — previously evaluated and rejected in SOURCE_ARCHITECTURE_AUDIT.md §6.

---

## 7. File-by-File Migration Matrix

Under Option A (recommended): **no file moves.** Only additions:

| Current path | Proposed path | Reason | References to update | Risk |
|---|---|---|---|---|
| — | `ml_results/README.md` (new) | Distinguish runtime-required vs evidence JSONs | none | None |
| — | `e2e/README.md` (new) | Distinguish browser-E2E vs DB-compat vs perf | none | None |

Under Option B, add these moves on top:

| Current path | Proposed path | Reason | References to update | Risk |
|---|---|---|---|---|
| `e2e/pg_compat.py` | `scripts/pg_compat.py` | Not a browser E2E; it's a DB-compat QA script | `ci.yml:81`, docs mentions | Low |
| `e2e/bench_perf.py` | `scripts/bench_perf.py` | Manual perf benchmark, not E2E | docs mentions only | Low |
| `ml_results/phase3_*.json`, `metrics_*.json`, `dataset_quality.json`, `india_model_comparison.json`, `source_provenance.json` (13 files) | `ml_results/evidence/` | Separate dev evidence from runtime asset | `tests/test_ml_reliability.py` (4 `RESULTS /` paths), `ml/phase3_audit.py`, `ml/train_eval.py`, `ml/india_pipeline.py` RESULTS writes, docs links | Medium |
| `research/Capstone Project.ipynb` | keep or `docs/research/` | Already correctly placed; moving adds a docs subdir for 1 file | none | Trivial either way |

**Files that must remain at root (verified):** `wsgi.py` (WSGI contract), `gunicorn.conf.py`, `vercel.json`, `alembic.ini`, `requirements*.txt`, `.env.example`, `README.md`, `.gitignore`.

---

## 8. Risk Register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Moving `ml_results/interval_validation.json` breaks `/api/model` | High if moved | High | **Never move it**; Option B keeps it at `ml_results/` root |
| Moving `models/` invalidates signed-artifact path assumptions | — | Critical | Do not move (not proposed) |
| `e2e/` file moves break CI paths | Low | Low | Update `ci.yml:81` in same commit; run e2e gate |
| `ml_results/evidence/` move breaks 4 test paths + 3 writer paths | Medium | Medium | Update all in one stage; pytest gate catches misses |
| Doc link rot from docs reorg | Low | Low | Docs have ~zero relative links (verified); still grep after |
| Accidental modification of signed artifacts | — | Critical | `git status` review + verify_artifacts.py after every stage |

---

## 9. Staged Implementation Plan (if approved)

**Stage 0 — Documentation only (Option A):** add `ml_results/README.md` + `e2e/README.md`. Validation: full gate (expect identical results). Risk: none. Rollback: delete 2 files.

**Stage 1 — e2e split (Option B only):** move `pg_compat.py`, `bench_perf.py` → `scripts/`; update `ci.yml:81` + docs. Validation: ci.yml path grep + `pg_compat` run + pytest. Rollback: `git mv` back.

**Stage 2 — ml_results evidence split (Option B only):** `mkdir ml_results/evidence`; `git mv` 13 JSONs; update `tests/test_ml_reliability.py`, `ml/phase3_audit.py`, `ml/train_eval.py`, `ml/india_pipeline.py`, docs. Validation: pytest + verify_artifacts + `/api/model` smoke (interval_validation.json still resolves). Rollback: `git mv` back.

**Stage 3 — Final verification:** full gate vs Phase-4 baseline + `git status` review + docs link grep.

Each stage is independently committable and reversible via `git mv`.

---

## 10. Validation Plan

Per stage and final: pytest (232), e2e (20), profile_isolation (11), pg_compat (14), verify_artifacts (24 signed), bandit `-ll`, pip-audit, alembic heads, `import wsgi`, `python -m app sweep`, route inventory diff, import-compat sweep, `git status` unexpected-file review, docs relative-link grep.

---

## 11. Final Root-Directory Proposal

**Unchanged.** The 9 tracked root files + `app/`, `ml/`, `models/`, `data/`, `ml_results/`, `migrations/`, `templates/`, `static/`, `tests/`, `e2e/`, `scripts/`, `research/`, `docs/`, `.github/` directories constitute a clean, conventional, professional root. No root cleanup is warranted — the earlier refactor already achieved it.

---

## Facts vs Recommendations vs Open Questions

- **Verified facts:** all path anchors, import graph, CI paths, dataset non-duplication, runtime-vs-dev split in `ml_results/` and `e2e/`.
- **Recommendations:** Option A (docs-only clarification) as default; Option B moves are available but optional.
- **Assumptions:** docs relative-link scarcity generalizes; `instance/history.db` is stale local state.
- **Open questions:** (1) Do you want physical moves at all, or is documentation sufficient? (2) Should `ml_results/` evidence move to `docs/` instead of a subdir? (3) Is `instance/` safe to delete locally? (it is untracked; no repo action needed either way)

**STOP — awaiting explicit approval before any folder reorganization.**
