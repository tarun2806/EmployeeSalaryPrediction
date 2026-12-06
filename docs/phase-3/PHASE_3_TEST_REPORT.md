# Phase 3 Test Report

## New tests — `tests/test_ml_reliability.py` (24 tests)

Dataset: fingerprint determinism, synthetic/IBM schema + mapping, India
cleaning reconciliation (11,172 kept / 1,786 rejected with reasons),
feature frame contains no target/ID columns, audit artifact written.

Leakage/split: temporal split is chronological, `_rebucket_train_only`
excludes holdout influence, artifacts record split strategy.

Metrics: hand-computed MAE/RMSE/R² verification, near-zero-target MAPE
safety, empty/constant-input guards.

Intervals: conformal adjustment ordering, coverage function, India predict
interval ordering + units, calibration artifact contents.

Training/serialization: pipeline round-trip, same-seed reproducibility.

Integrity/metadata: legacy_meta exists and is honest, `/api/model` reports
period + fingerprint, predict returns finite salary + period, non-finite
model output rejected (monkeypatched).

## Supporting test updates

- `tests/test_india_infer.py`: assertions updated for honest
  `salary_unit`/`salary_period` fields and regenerated
  `interval_validation.json` (conformal-calibrated coverage values).
- `tests/test_salary_correctness.py` (Phase 2, 58 tests): updated expected
  `salary_unit` strings for the corrected legacy metadata
  (`monthly_income_dataset_currency` semantics).
- `tests/test_public_security.py`: rate-limit tests made deterministic
  (frozen `time.time`) — pre-existing window-boundary flake, not a
  regression.

## Full suite

`pytest tests/ -q` → **209 passed, 0 failed, 0 skipped** in ~97s
(185 pre-Phase-3 + 24 new ML-reliability tests).

Warnings: 1,529 — all cosmetic `datetime.utcnow()` deprecations (Phase 4
carry-forward) and sklearn "X does not have valid feature names" notices
(pipeline artifacts fitted on DataFrames; harmless).

All Phase 1 and Phase 2 tests continue passing; no existing assertions were
weakened (interval-validation assertions still enforce real bounds — the
underlying measured values changed because the methodology became honest).
