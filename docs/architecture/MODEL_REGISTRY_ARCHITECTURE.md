# Model Registry Architecture

`models/registry.json` is the single source of truth for which model
versions exist and which is active.

```json
{
  "active": "v2-ibm",
  "versions": {
    "legacy":        { "dir": "models",           "meta_file": "models/legacy_meta.json", ... },
    "v2-ibm":        { "dir": "models/v2",        "meta_file": "models/v2/meta.json", ... },
    "india-salary":  { "dir": "models/india_candidate", "kind": "india_salary", ... }
  }
}
```

## Resolution

1. `ESPS_MODEL_VERSION` env var wins; else `registry.active`.
2. `dir` locates artifacts; `kind` selects the inference path:
   - `standard` (default): joblib artifacts — attrition classifier +
     salary regressor + scalers + label encoders (`le_*`).
   - `india_salary`: quantile regressors via `ml/india_infer.py`
     (salary-only; no attrition model).
3. `meta_file` supplies `salary_unit`/`salary_period`, feature fields,
   categories, training provenance — drives API payloads, bulk column
   mapping, UI labels.

## Integrity

- `models/SHA256SUMS` covers **every file under `models/`** (24 entries:
  pickles, JSON metadata, taxonomy CSV, registry itself, legacy_meta).
- `_verify_model_manifest()` runs before any `joblib.load`: missing file,
  checksum mismatch, or path escape → `load_all()` fails → API returns
  `503 MODELS_UNAVAILABLE` (fail closed, no partial load).
- Optional detached Ed25519 signature (`SHA256SUMS.sig` + `release.pub`)
  verified first when present; incomplete bundles fail closed.
  See `docs/phase-6/MODEL_ARTIFACT_SIGNING.md`.
- CI runs `scripts/verify_artifacts.py models` (same checks, no app import).

## Versioning rules

- Retraining → **new version directory + new registry entry**; never
  overwrite artifacts in place.
- `active` flips only with a complete, manifest-consistent bundle.
- Rollback = restore previous `registry.json` + artifact tree together
  (all git-tracked; `git checkout <ref> -- models/`).
- `legacy` is retained deliberately: it is the documented demo baseline
  with honest "~zero holdout skill" metadata — not silently deleted.

## Inventory (verified against SHA256SUMS)

| Version | Artifacts | Status |
|---|---|---|
| legacy | attr_model/sal_model + scalers + 3 label encoders + legacy_meta.json | registered, verified |
| v2-ibm (active) | same 7 pickles in `v2/` + meta.json | registered, verified |
| india-salary | salary_q10/q50/q90 + preprocess.json + meta.json + calibration.json + job_taxonomy.csv | registered, verified |
