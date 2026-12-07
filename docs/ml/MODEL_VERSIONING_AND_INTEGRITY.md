# Model Versioning & Artifact Integrity

## Manifest

`models/SHA256SUMS` — SHA-256 over **24 artifacts** (all `*.pkl`, `*.json`,
`*.csv` under `models/`). Regenerated in Phase 3 to cover previously-missing
inference inputs: `india_candidate/job_taxonomy.csv`,
`india_candidate/preprocess.json`, `india_candidate/calibration.json`,
`legacy_meta.json`, `registry.json`.

Verification at load: `app/main.py` verifies every loaded artifact against the
manifest; missing files and hash mismatches fail closed (model unavailable,
clear error — no silent fallback to unverified artifacts). Path traversal is
not possible — manifest keys are fixed relative paths, lookups are by
artifact role, not user input.

## Version registry

`models/registry.json` — versions `legacy`, `v2-ibm`, `india-salary`
(candidate). `ESPS_MODEL_VERSION` selects active; rollback tested
(`test_rollback_to_legacy`).

## Metadata honesty (Phase 3 changes)

- `models/legacy_meta.json` (new): declares `salary_unit =
  "annual_unspecified_currency"`, dataset fingerprint, real holdout metrics
  (R² ≈ 0 — model is non-predictive on synthetic data), explicit caveats.
- `models/india_candidate/meta.json`: evaluation block updated to
  **temporal-split** metrics (MAE ₹471,463 / R² 0.564 / MedAE ₹202,451,
  GradientBoosting) superseding optimistic random-split numbers; dataset +
  taxonomy fingerprints added; conformal caveat added.
- `models/india_candidate/preprocess.json`: now reproducible via
  `india_pipeline.write_preprocess_artifact()` — dataset_fingerprint
  `7c41cdb2…`, taxonomy_fingerprint `6bb057f3…` pin exact input versions.
  Verified: regenerated buckets have identical membership (list order may
  differ by pandas version; inference uses sets).
- `models/india_candidate/calibration.json` (new): conformal adjustment +
  provenance + caveats.

## `/api/model` endpoint

Exposes: active_version, available_versions, features, categories,
kind, salary_unit, salary_period, dataset, dataset_fingerprint, trained_at,
evaluation metrics, caveats, job_families, and (India) interval calibration
summary. **Not exposed**: filesystem paths, dataset rows, secrets, internal
config. Verified by `test_app_india_model_info` / standard-model tests.

## Reproducibility status

| Artifact | Reproducible? |
|---|---|
| India q10/q50/q90 pkls | `india_pipeline.run_all()` (deterministic seeds; retrains on 100% clean data) |
| preprocess.json | `write_preprocess_artifact()` (added Phase 3) |
| job_taxonomy.csv | `build_taxonomy()` in pipeline |
| calibration.json | `india_interval_experiment()` in `ml/phase3_audit.py` |
| legacy/v2 artifacts | `train.py` / `ml/train_eval.py` |
| SHA256SUMS | regenerate via `find models -name '*.pkl' -o ... | xargs shasum -a 256` |

## Remaining gaps

- Manifest itself is unsigned — a tamperer who can rewrite both artifact and
  manifest defeats it. Acceptable for this deployment tier; a signed manifest
  or hash pinned in env/release config is the production answer (Phase 4+).
- No automated check that `SHA256SUMS` covers *every* file under `models/`
  at test time — coverage is by convention (`*.pkl/*.json/*.csv` glob).
  Integrity itself is tested in `tests/test_security_hardening.py`
  (`test_model_manifest_exists_and_verifies`,
  `test_model_manifest_detects_tampering`,
  `test_model_manifest_rejects_path_escape`).
