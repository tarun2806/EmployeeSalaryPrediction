# Repository Naming & Reference Integrity Audit

Mandatory naming/reference pass executed on top of the `app/` package
refactor. Scope: every tracked source, doc, config, test, script, dataset
and folder. Constraint honored throughout: **no behavior change** — renames
and reference updates only; signed artifacts, migrations, workflows and
deployment entry points verified after every move.

## A. Naming conventions adopted

- **Python modules**: descriptive `snake_case` (`app/main.py`,
  `app/db_models.py`, `app/salary_utils.py`, `ml/india_infer.py`, …).
- **Tests**: named for the component/behavior under test
  (`test_predict.py`, `test_model_versions.py`, `test_backend.py`), never
  for development phases.
- **E2E/scripts**: named for the operation (`run_e2e.py`, `bench_perf.py`,
  `pg_compat.py`, `profile_isolation.py`, `verify_artifacts.py`).
- **Docs**: subject-based directories (`docs/salary|ml|backend|frontend|
  release|security|architecture|deployment`) with subject-based filenames;
  the `PHASE_N_*`/`FINAL_*` prefixes were development-progress markers, not
  subjects.
- **Data**: all source datasets under `data/raw/`, cleaned under
  `data/processed/`, generated under `data/synthetic/` — no loose files at
  `data/` root.

## B. Phase-based names — disposition

Phase numbers were **development-order labels**, not technical subjects.
The audit reports inside each dir are permanent documentation (living
`REMAINING_ISSUES`, reference architectures), so directories and
`PHASE_N_*`/`FINAL_*` filenames were renamed to subject names. Doc
*titles and content* still say "Phase N" — that is the historical record
and was intentionally preserved.

| Old | New | Subject |
|---|---|---|
| `docs/phase-2/` | `docs/salary/` | salary calculation correctness, data contract, bulk/export rules |
| `docs/phase-3/` | `docs/ml/` | ML reliability, leakage, validation, intervals |
| `docs/phase-4/` | `docs/backend/` | DB, migrations, rate limits, health, observability |
| `docs/phase-5/` | `docs/frontend/` | UX, accessibility, responsive, design system, screenshots |
| `docs/phase-6/` | `docs/release/` | CI/CD, deployment, signing, monitoring, backup/DR |
| `PHASE_N_AUDIT.md` (×5) | `AUDIT.md` (per dir) | implementation audit |
| `PHASE_N_TEST_REPORT.md` (×4) | `TEST_REPORT.md` | test evidence |
| `PHASE_N_REMAINING_ISSUES.md` (×5) | `REMAINING_ISSUES.md` | living issue tracker |
| `PHASE_4_BACKEND_AUDIT.md`, `PHASE_5_UX_AUDIT.md`, `PHASE_6_RELEASE_AUDIT.md` | `AUDIT.md` | same pattern |
| `FINAL_RELEASE_CHECKLIST.md` | `docs/release/RELEASE_CHECKLIST.md` | release gate |
| `FINAL_SECURITY_AUDIT.md` | `docs/release/SECURITY_AUDIT.md` | release security review |
| `FINAL_TEST_REPORT.md` | `docs/release/TEST_REPORT.md` | release test evidence |
| `FINAL_FOLDER_STRUCTURE.md` | `docs/architecture/REPOSITORY_STRUCTURE.md` | folder reference |
| `FINAL_RELEASE_STATUS.md` | `docs/deployment/RELEASE_STATUS.md` | release status |
| `e2e/run_phase5.py` | `e2e/run_e2e.py` | Playwright browser suite |
| `e2e/bench_phase6.py` | `e2e/bench_perf.py` | perf/capacity benchmark |
| `tests/test_phase2.py` | `tests/test_model_versions.py` | model-version selection matrix |
| `tests/test_phase4.py` | `tests/test_backend.py` | backend infra (migrations, limits, health) |
| `static/script.js` | `static/app.js` | main frontend bundle (was generic) |
| `data/ibm_hr_attrition.csv` | `data/raw/ibm_hr_attrition.csv` | canonical dataset location |

## C. Files renamed for content/name mismatch or duplication

| Old | New | Reason |
|---|---|---|
| `data/employee_attrition_data.csv` (root) | **deleted** | byte-identical duplicate (md5 `bfc7d051…`) of `data/raw/` copy; `ml/datasets.py` repointed to `raw/` |
| `data/india_salary_benchmarks_2026_sample.csv` (root) | **deleted** | byte-identical duplicate (md5 `41d280a0…`) of `data/raw/` copy |
| `data/Occupation Wages   Official website of Labour Bureau…csv` | **deleted** | byte-identical duplicate (md5 `475f076f…`) of `data/raw/labour_bureau_wages.csv` with a misleading scraped-page filename; zero code references |
| `data/ibm_hr_attrition.csv` (root) | `data/raw/ibm_hr_attrition.csv` | only non-duplicate straggler; `ml/datasets.py` repointed |

`data/` root now contains only `raw/`, `processed/`, `synthetic/`.

## D. Names intentionally retained

| Name | Why |
|---|---|
| `models/v2/` | version identifier bound to `registry.json` (`v2-ibm`), `SHA256SUMS` and the Ed25519 signature — renaming would break the signed manifest |
| `models/india_candidate/` | registered model directory referenced by registry + inference |
| `ml/phase3_audit.py` + `ml_results/phase3_*.json` | chronological audit-evidence generator and its signed-adjacent outputs; names match the evidence they produce; imported by `tests/test_ml_reliability.py` |
| `models/india_candidate/calibration.json` `"phase": "phase-3"` | inside a SHA256SUMS-listed artifact — metadata is signed, must not be edited |
| `feature/aurora-phase-1-foundation` (branch) | git history; preserved remote branch |
| `docs/*/AUDIT.md` titles "Phase N …" | historical record inside documents — content unchanged |
| `docs/release/RELEASE_CHECKLIST.md` "17 phase-6 docs" | completed checklist item — point-in-time record |
| `ml_results/*.json`, `MAIN_BRANCH_DIVERGENCE_AUDIT.md`, `INTEGRATION_DECISIONS.md` | generated/historical evidence — old path strings intentionally kept |
| `e2e/pg_compat.py`, `profile_isolation.py`, `bench_perf.py`, `run_e2e.py` | already operation-descriptive |
| `templates/index.html`, `wsgi.py`, `gunicorn.conf.py`, `alembic.ini`, `vercel.json` | standard/conventional names |

## E. References updated

- **Python**: `ml/datasets.py` (`SYNTHETIC_CSV`, `IBM_CSV` → `data/raw/`),
  `ml/phase3_audit.py` (dataset `file` strings → `data/raw/`),
  `tests/test_security_hardening.py` (probe path → `/data/raw/ibm_hr_attrition.csv`),
  `tests/test_history_rbac.py` (`static/script.js` → `static/app.js`),
  `tests/test_backend.py` docstring de-phased.
- **Frontend**: `templates/index.html` script src → `/static/app.js`.
- **E2E**: `run_e2e.py` `SHOTS` → `docs/frontend/screenshots/` + docstring;
  `bench_perf.py` usage string.
- **CI**: `.github/workflows/e2e.yml` → `python e2e/run_e2e.py`.
- **Code comments**: `app/__main__.py`, `ml/artifact_signing.py`,
  `.env.example` → `docs/release/…` paths.
- **Docs**: all `docs/phase-N/…` path strings → new subject dirs; all
  `PHASE_*`/`FINAL_*` filename references → new names; `static/script.js` →
  `static/app.js`; `run_phase5.py`/`bench_phase6.py`/`test_phase*.py`
  references → new names (35 files touched by the reference pass).
- **README**: layout tree + Documentation section rewritten for subject dirs.

## F. Reference-integrity validation

| Check | Command / method | Result |
|---|---|---|
| Old-path sweep | repo-wide grep for `phase-N`, `run_phase5`, `bench_phase6`, `test_phaseN`, `PHASE_*`, `FINAL_*`, `script.js`, old `data/` paths | only intentional historical/evidence matches remain (see D) |
| Python imports | `import app, app.db_models, app.salary_utils, wsgi`; `ml.datasets` loads moved CSVs | OK |
| pytest | `.venv/bin/python -m pytest tests/ -q` | **232/232** |
| Playwright | `.venv/bin/python e2e/run_e2e.py` | **20/20** (screenshots → `docs/frontend/screenshots/`) |
| Isolation | `e2e/profile_isolation.py` | **11/11** |
| Manifest+signature | `scripts/verify_artifacts.py` | OK — 24 artifacts (signed files untouched) |
| Bandit | `bandit -r app/ ml/ scripts/ -ll -q` | 0 issues |
| Alembic | `alembic heads` → `0003_window_end`; fresh `upgrade head` verified earlier this session | OK — revision files untouched |
| Static/template | E2E dashboard + `/static/app.js` load (20/20 incl. JS-error check) | OK |
| Markdown links | docs use inline-code paths, not relative links — all path strings updated; no broken `](…)` links exist | OK |
| Workflows | `e2e.yml` command path verified; `ci.yml`/`security.yml` have no renamed-file refs (bandit covers `app/`, `ml/`, `scripts/`) | OK |
| Notebook | `research/Capstone Project.ipynb` — zero path references to renamed files | OK |
| Model registry/manifest | `registry.json`, `SHA256SUMS(.sig)`, `release.pub`, `models/v2|india_candidate` — untouched; verify_artifacts OK | OK |

## G. Unresolved / accepted references

- `ml_results/phase3_*.json` and `calibration.json`'s `"phase": "phase-3"`
  field: signed/evidence artifacts — renaming would break integrity
  verification or falsify provenance. Documented, not changed.
- Historical docs retain "Phase N" in titles/prose — intentional.
- `docs/release/RELEASE_CHECKLIST.md` still lists "17 phase-6 docs written"
  as a completed historical item.
