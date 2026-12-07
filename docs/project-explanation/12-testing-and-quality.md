# 12 — Testing & Quality Assurance

*All counts below are from test functions counted in source this session; suite totals verified by actual runs.*

## Test inventory (pytest — `tests/`, flat layout, `conftest.py` centralizes fixtures)

| File | Tests | Validates |
|---|---|---|
| `test_predict.py` | 6 | Single-prediction API contract |
| `test_models.py` | 5 | Model artifacts exist, `_encode_row`/`_predict_row`, `load_all` |
| `test_model_versions.py` | 10 | Version switching via `ESPS_MODEL_VERSION`, v2 payload schema |
| `test_backend.py` | 23 | Backend integration, legacy-DB migration preserving data |
| `test_bulk.py` | 6 | Bulk upload/validate/process basics |
| `test_bulkplan.py` | 13 | Bulk planning workflow, salary units, scenario |
| `test_salary_correctness.py` | 36 | Salary math, units, periods, bulk salary metadata, india bulk |
| `test_india_infer.py` | 13 | India inference, interval ordering, rollback to legacy |
| `test_india_pipeline.py` | 10 | India training pipeline, dataset sha256 integrity |
| `test_ml_reliability.py` | 24 | Metric artifacts, interval calibration, leakage checks |
| `test_admin_auth.py` | 12 | Admin/user management authz |
| `test_public_security.py` | 18 | Public endpoint hardening |
| `test_security_hardening.py` | 27 | Rate limits, manifest tamper, path traversal, secrets |
| `test_history_rbac.py` | 7 | History/org RBAC scoping |
| **Total** | **232** | (verified: `pytest tests/ -q` → 232 passed) |

Key fixtures: `conftest.py` defaults `ESPS_MODEL_VERSION=legacy` (fast, small artifacts) and isolates `ESPS_DB_PATH`/tmp DBs per test.

## E2E & QA scripts (`e2e/`)

| Script | Checks | Result (this session) |
|---|---|---|
| `run_e2e.py` | Playwright: 20 checks — login, predict, model info, bulk validate/process/results/export, scenario, history, responsive 375/768/1920, a11y landmarks/labels/focus, no uncaught JS errors | **20/20** |
| `profile_isolation.py` | 11 checks — multi-profile/org data isolation, IndexedDB fallback, storage-unavailable path | **11/11** |
| `pg_compat.py` | 14 checks — fresh PG16 migrate-to-head, timestamptz, pool pre-ping, health/ready/model, atomic rate limit, cleanup, constraints+rollback, legacy DB stamp/upgrade/data-preserved/backfill/rate-limit migration | **14/14** |
| `bench_perf.py` | Manual perf benchmark (predict p50, 5k-row bulk timing) | manual only |

## Security & artifact gates

| Check | Command | Result |
|---|---|---|
| Bandit SAST | `bandit -r app/ ml/ scripts/ -ll -q` | clean (3 documented `nosec` false-positives) |
| Dependency audit | `pip-audit -r requirements.txt` | no known vulnerabilities |
| Artifact integrity | `python scripts/verify_artifacts.py models` | 24 artifacts, Ed25519 signature valid |
| Secret scan | CI `security.yml` job | pass |

## CI workflows (`.github/workflows/`)

| Workflow | Jobs | Purpose |
|---|---|---|
| `ci.yml` | backend-tests, test, model-artifact-integrity, postgres-tests, dependency-audit | Core suite on every push/PR |
| `e2e.yml` | playwright, secret-scan(ish) | Browser E2E + profile isolation; uploads `e2e/report/` |
| `security.yml` | sast (bandit), dependency-audit, secret-scan, model-artifact-integrity | Security gate |

All 8 required status checks green on `main` @ `dcce3af` (verified via GitHub API this session).

## Notable test-design decisions (verified)

- **Monkeypatch retargets after refactor:** tests patch owning modules (`appmod.registry.MODELS_PATH`, `appmod.bulk.XLSX_MAX_UNCOMPRESSED`, `appmod.prediction._predict_row`, `appmod.maintenance.run_cleanup`, `appmod.config.PREDICT_RATE_LIMIT`) — service calls use module-attribute style so patches propagate.
- **Metric-artifact assertions:** `test_ml_reliability` reads `ml_results/phase3_*.json` — retraining without updating evidence breaks tests (intentional drift detection).
- **Dataset sha256 assertions:** `test_india_pipeline` verifies `dataset_quality.json` hashes match current CSVs.
- **Sensitive-file probe:** `test_sensitive_files_not_served` asserts `/models/registry.json`, `/history.db`, `/.env`, `/data/...`, `/ml_results/...`, traversal paths all return 404/405.

## Gaps (honest)

- No coverage report enforced (no `--cov-fail-under`).
- `bench_perf.py` is manual — no perf regression gate in CI.
- No visual-regression baselines for screenshots (screenshots are evidence artifacts, not assertions).
- `PredictionHistory`/`history` table has no route coverage because no route uses it.
