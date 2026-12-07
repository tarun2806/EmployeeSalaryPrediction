# ML Model & Artifact Asset Cleanup Audit

**Baseline:** post-Phase-4 working tree (Option B decomposition complete, uncommitted).
**Mode:** READ-ONLY. No files deleted, moved, renamed or modified except this report.
**Scope:** `ml/`, `models/`, `ml_results/`, `data/` and every `.pkl`/`.joblib`/`.json`/`.bin` artifact in the repo.

**Headline result:** after tracing every artifact through registry → loader → route → test → CI → signature manifest, **the deletion list is empty or near-empty**. Every trained artifact is either (a) signature-protected and runtime-reachable, or (b) referenced by tests, training scripts, or audit evidence. Details and the two borderline candidates below.

---

## 1. Complete ML Asset Inventory

### `models/` — 6.0 MB, 27 files — ALL signature-protected

`models/SHA256SUMS` lists exactly 24 artifacts; `SHA256SUMS.sig` + `release.pub` form the Ed25519 chain. `app/registry.py::_verify_model_manifest` fails closed if any listed file is missing, modified, or if an unlisted file appears inside `models/` (manifest covers the whole tree). **Every file under `models/` is integrity-chained.**

| File | Size | Classification | Evidence |
|---|---|---|---|
| `registry.json` | 781 B | REQUIRED_PRODUCTION | Read by `active_models_dir()` every `load_all()`; defines all 3 versions |
| `SHA256SUMS` / `.sig` / `release.pub` | ~2.3 KB | REQUIRED_DEPLOYMENT | Verified at every model load; `scripts/verify_artifacts.py`, CI |
| `legacy_meta.json` | 2.7 KB | REQUIRED_PRODUCTION | `meta_file` for `legacy` version; read by `load_all()`; asserted by `test_ml_reliability.py:242` |
| `sal_model.pkl` `sal_scaler.pkl` `attr_model.pkl` `attr_scaler.pkl` `le_gender.pkl` `le_dept.pkl` `le_title.pkl` (root) | ~1.4 MB total | REQUIRED_PRODUCTION + REQUIRED_TESTING | The `legacy` registry version's `dir: "models"`. `load_all()` joblib-loads all 7 for any `standard`-kind version. **conftest.py:40 defaults `ESPS_MODEL_VERSION=legacy`** — the entire pytest suite runs against these. `test_rollback_to_legacy` (test_india_infer.py:90) proves rollback. |
| `v2/sal_model.pkl` `v2/sal_scaler.pkl` `v2/attr_model.pkl` `v2/attr_scaler.pkl` `v2/le_gender.pkl` `v2/le_dept.pkl` `v2/le_title.pkl` `v2/meta.json` | ~615 KB | REQUIRED_PRODUCTION | **Active production version** (`registry.json: "active": "v2-ibm"`). Same 7-pkl contract; `meta.json` is its `meta_file`. |
| `india_candidate/salary_q10.pkl` `salary_q50.pkl` `salary_q90.pkl` | ~4.2 MB | REQUIRED_PRODUCTION | Loaded by `ml/india_infer.py:31` for `india-salary` version; quantile regression ensemble |
| `india_candidate/meta.json` | 1.4 KB | REQUIRED_PRODUCTION | Read by `india_infer._load()` |
| `india_candidate/preprocess.json` | 1.9 KB | REQUIRED_PRODUCTION | Feature-contract artifact read by `india_infer._load()` |
| `india_candidate/calibration.json` | 915 B | REQUIRED_PRODUCTION | Interval-calibration artifact read by `india_infer` |
| `india_candidate/job_taxonomy.csv` | 1.0 MB | REQUIRED_PRODUCTION | Canonical taxonomy loaded by `india_infer` (`TAXONOMY_CSV`); **also the signed copy** — the `data/processed/job_taxonomy.csv` twin is the unsigned pipeline output |

### `ml/` — 9 Python modules (no weights here)

| File | Classification | Evidence |
|---|---|---|
| `india_common.py` | REQUIRED_PRODUCTION | Shared contract imported by `india_infer` (runtime) and `india_pipeline` (dev) |
| `india_infer.py` | REQUIRED_PRODUCTION | Lazy-imported by `app/registry.py:133`, `app/routes/public.py`, `app/bulk_india.py`; sys.modules-verified free of trainer deps |
| `artifact_signing.py` | REQUIRED_PRODUCTION | Called by `registry._verify_model_manifest` at every load |
| `india_pipeline.py` | REQUIRED_TRAINING | Trains india_candidate artifacts; used by `tests/test_india_pipeline.py`, `test_ml_reliability.py` |
| `train_eval.py` | REQUIRED_TRAINING | Produces `models/v2/*` + `ml_results/metrics_*.json`; documents reproducibility |
| `datasets.py` | REQUIRED_TRAINING | Dataset loaders + quality reports; used by `train_eval`, tests |
| `synthetic_generator.py` | REQUIRED_TRAINING | Generates `data/synthetic/workforce_synthetic_50k.csv` |
| `phase3_audit.py` | HISTORICAL_OR_AUDIT + REQUIRED_TESTING | Writes 7 `phase3_*.json` evidence files; imported by `test_ml_reliability.py` |

### `ml_results/` — 14 JSONs, 100 KB

| File | Classification | Evidence |
|---|---|---|
| `interval_validation.json` | **REQUIRED_PRODUCTION** | Read per-request by `/api/model` (`app/routes/public.py:221`); asserted by `test_india_infer.py` |
| `phase3_dataset_audit.json` | REQUIRED_TESTING + HISTORICAL | Read by `test_ml_reliability.py:73` |
| `phase3_india_comparison_time.json` | REQUIRED_TESTING + HISTORICAL | Read by `test_ml_reliability.py:106` |
| `phase3_india_comparison_random.json` | REQUIRED_TESTING + HISTORICAL | Read by `test_ml_reliability.py:118` |
| `phase3_interval_calibration.json` | REQUIRED_TESTING + HISTORICAL | Read by `test_ml_reliability.py:185` |
| `dataset_quality.json` | REQUIRED_TESTING | Read by `test_india_pipeline.py:16` (sha256 assertions); written by `india_pipeline.py:414` |
| `india_model_comparison.json` | REQUIRED_TESTING | Read by `test_india_pipeline.py:59`; written by `india_pipeline.py:226` |
| `source_provenance.json` | HISTORICAL_OR_AUDIT | Written by `india_pipeline.py:415`; data-provenance evidence |
| `metrics_ibm.json` | HISTORICAL_OR_AUDIT | Written by `train_eval.py:296` (`metrics_<dataset>.json`); referenced by `MODEL_COMPARISON_REPORT.md`; appears in security test only as a *path-probe string* (asserts it is NOT served) |
| `metrics_synthetic.json` | HISTORICAL_OR_AUDIT | Same — `train_eval` output; cited in `india_pipeline.py:412` note + docs |
| `phase3_error_analysis.json` | HISTORICAL_OR_AUDIT | Written by `phase3_audit.py`; cited by `docs/ml/MODEL_ERROR_ANALYSIS.md` |
| `phase3_legacy_eval.json` | HISTORICAL_OR_AUDIT | Written by `phase3_audit.py`; honest-evaluation evidence for legacy model |
| `phase3_split_comparison.json` | HISTORICAL_OR_AUDIT | Written by `phase3_audit.py`; cited by docs |
| `phase3_v2_integrity.json` | HISTORICAL_OR_AUDIT | Written by `phase3_audit.py`; integrity evidence |

### `data/` — 13 MB (datasets, not model weights)

| File | Classification | Evidence |
|---|---|---|
| `raw/Salary_Data.csv` (454 B, 30 rows) | HISTORICAL_OR_AUDIT | Only referenced as provenance note in `phase3_audit.py:125`; original Kaggle demo |
| `raw/employee_attrition_data.csv` | REQUIRED_TRAINING | `datasets.py:18`, `india_pipeline.py:26` |
| `raw/ibm_hr_attrition.csv` | REQUIRED_TRAINING | `datasets.py:19`; v2 training source |
| `raw/india_salary_benchmarks_2026_sample.csv`, `raw/labour_bureau_wages.csv` | REQUIRED_TRAINING | `india_pipeline` provenance records |
| `processed/india_salary_clean.csv` | REQUIRED_TRAINING + audit | Read by `phase3_audit.py` (×3), `test_ml_reliability.py` (×3), `synthetic_generator.py:14`; pipeline output |
| `processed/india_salary_rejected.csv` | HISTORICAL_OR_AUDIT | Written by `india_pipeline.py:438`; rejection-reason evidence; not read by code |
| `processed/job_taxonomy.csv` | REQUIRED_TRAINING | Read by `test_india_pipeline.py:42`; pipeline output (unsigned twin of signed artifact copy) |
| `synthetic/workforce_synthetic_50k.csv` + `generation_meta.json` | REQUIRED_TRAINING | Output of `synthetic_generator.py`; consumed by `datasets.py`/`train_eval` |

---

## 2. Production Model Identification — VERIFIED

- **Active production model:** `v2-ibm` (`models/registry.json` → `"active": "v2-ibm"`, `dir: "models/v2"`).
- **Load path:** `create_app` → `load_all()` → `active_models_dir()` → `_verify_model_manifest()` (SHA256+Ed25519, fail-closed) → `joblib.load` ×7 from `models/v2/`.
- **Alternate runtime version:** `india-salary` (`ESPS_MODEL_VERSION=india-salary`), loaded via `india_infer._load()` from `models/india_candidate/`. Exercised by `test_india_infer.py`, `test_salary_correctness.py` india fixtures, and bulk-India routes.
- **Rollback version:** `legacy` (root pkls). Not dead code — it is the pytest default (`conftest.py:40`) and an explicitly tested rollback target. The registry's three-version design is a deliberate compatibility feature; the prompt's "superseded" category does not apply because rollback is a supported, tested code path.

## 3. Duplicate / Superseded Analysis

| Candidate | Finding | Verdict |
|---|---|---|
| Root `*.pkl` (legacy) vs `v2/*.pkl` | Same 7 filenames, **different bytes** (different sha256 in manifest; v2 `le_gender.pkl` happens to be byte-identical to legacy's — encoder artifact, still required per-version) | NOT duplicates — separate registry versions |
| `data/processed/job_taxonomy.csv` vs `models/india_candidate/job_taxonomy.csv` | **Byte-identical** (md5 `9131dfb7…` both) | Intentional: unsigned pipeline output vs **signed runtime artifact**. The signed copy must stay; the data copy is provenance/reproducibility. Neither is deletable. |
| `metrics_synthetic.json` / `metrics_ibm.json` | Written by `train_eval.py`, read by no code (only docs + a negative-path security probe) | HISTORICAL evidence, ~few KB. Retain per "historical evidence" rule. |
| `india_salary_rejected.csv` | Write-only pipeline output | Rejection audit trail; retain. |
| Stray `.joblib`/`.bin`/`.pt`/`.onnx` | `find` across repo: **none exist** | — |

## 4. Proposed Deletion List

**EMPTY.** No file meets the bar for safe deletion:

- Every `.pkl` under `models/` is inside the signed manifest — deleting any fails `_verify_model_manifest` at next `load_all()` (fail-closed → app cannot serve predictions). Removing an artifact would also require regenerating `SHA256SUMS`, re-signing with the Ed25519 key, and bumping `release.pub` trust — explicitly prohibited by the preservation rules.
- Every `ml_results/*.json` is referenced by code, tests, or docs; the 5 write-only audit JSONs are historical evidence the project rules say to retain.
- Every `data/` file is consumed by training/audit code or is provenance evidence.
- `VERIFIED_UNUSED`: **none found.** `UNCERTAIN`: none — every file's usage was traced to a concrete reference.

**Storage-reduction estimate if the empty list is accepted: 0 bytes.** `models/` is 6 MB total; the largest single artifacts (india q10/q50/q90 pkls, ~4.2 MB) are the active alternate production model and cannot be touched.

## 5. Dependencies & Risks of the (empty) Proposal

| Action | Dependency | Risk |
|---|---|---|
| Delete nothing | — | None |
| *If* future cleanup is desired | Would require: registry edit, manifest regen, re-sign, release.pub rotation, test updates, docs updates | High — integrity chain is deliberately fail-closed |

## 6. Validation & Rollback Plan (for the approved state)

Since the proposal is "delete nothing," validation = confirm the tree is unchanged:

1. `git status` — expect only the already-untracked Phase 1–4 files + this report.
2. `python scripts/verify_artifacts.py models` — 24 artifacts, signature valid.
3. `pytest tests/ -q` — 232/232 (baseline).
4. `python -m alembic heads`, `import wsgi` — unchanged.
5. Rollback: N/A (no mutations performed or proposed).

## 7. Optional Future Candidates (NOT proposed now — flagged for awareness only)

These are the only files a future audit could revisit **with explicit approval**, and even then only after deciding the project's evidence-retention policy:

- `ml_results/{metrics_ibm,metrics_synthetic,phase3_error_analysis,phase3_legacy_eval,phase3_split_comparison,phase3_v2_integrity}.json` (~30 KB) — write-only audit evidence; moving to `docs/ml/evidence/` would be a *relocation*, not deletion, and requires updating `phase3_audit.py` output paths + doc links.
- `data/raw/Salary_Data.csv` (454 B) — 30-row demo, provenance-only.

Neither is worth the churn; both are retained here per the historical-evidence rule.

---

**STOP — awaiting explicit approval. Recommendation: approve the empty deletion list (no files removed).**
