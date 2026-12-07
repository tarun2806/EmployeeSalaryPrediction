# Phase 2 Test Report

## Baseline (before Phase 2 changes)

- Branch: `feature/aurora-phase-1-foundation`, HEAD `4e7fe62`
- Phase 1 state verified present: token-gated ephemeral bulk jobs,
  browser-local IndexedDB history, hardened uploads, SHA-256 model
  manifest, security headers/CORS, `docs/security/*`.
- Pre-change suite: 127 tests (all passing at end of security phase).

## Final result

```
pytest tests/ -q
185 passed, 0 failed, 0 skipped in ~96s
```

- Tests collected: **185** (was 127 → **+58 new**)
- Passed: **185** · Failed: **0** · Skipped: **0**
- Warnings: `DeprecationWarning: datetime.utcnow()` (cosmetic,
  documented in REMAINING_ISSUES → Phase 4) and sklearn
  `UserWarning: X does not have valid feature names` (pre-existing,
  cosmetic). No warnings introduced by Phase 2 logic.

## New tests — `tests/test_salary_correctness.py` (58)

| Area | Tests |
|------|-------|
| `salary_utils` unit/validation | `to_decimal` accept/reject matrix (incl. NaN/inf/bool/>1e9), monthly↔annual conversion + round-trip, `money_out` HALF_UP rounding, `validate_percent` bounds, `period_of_salary_unit` mapping — ~20 |
| Scenario math | 0%/10%/−50%/−100%, monthly vs **annual period** (no silent /12), cap in native period, budget=annual cost, dept overrides, invalid configs (NaN/inf/out-of-range/non-dict), purity/no-compounding, failed-row skipping, bad period — ~15 |
| Bulk validation (API) | row-count reconciliation incl. blank rows, negative/huge salary rejection, summary unit metadata, monthly scenario via API, CSV+XLSX export consistency + formula injection, legacy `/api/bulk_predict` metadata — ~8 |
| Statistics | `_stats` empty/single/identical/missing, `_dept_stats` grouping, `_bulk_summary` reconciliation — ~3 |
| India model path | annual passthrough, monthly column ×12, annual-period scenario, blank/duplicate/bad-title reconciliation, bad-salary rejection — ~6 |
| Regression fix | `test_predict_rate_limited_per_ip`, `test_bulk_rate_limited` made deterministic (frozen `time.time`) — pre-existing fixed-window flake, ~13% failure chance; asserted behavior unchanged |

## Regression coverage (Phase 1 preserved)

All prior suites re-run green: `test_public_security.py` (anonymous
predict/bulk/scenario/export, token isolation, expired-job 404, no job
enumeration, no server-side history API, rate limits, upload limits,
proxy-header spoofing), `test_security_hardening.py` (magic bytes,
zip-bomb, NaN/inf, Retry-After, request IDs, admin guard),
`test_admin_auth.py` (RBAC/CSRF), `test_bulkplan.py`, `test_history_rbac.py`,
`test_india_infer.py`, `test_india_pipeline.py`, `test_models.py`,
`test_model_versions.py` (model-version matrix), `test_predict.py`, `test_bulk.py`.

## Manual verification

- `python -c "import app, salary_utils"` — clean import.
- Dev server smoke-tested earlier at `http://127.0.0.1:5000`.
- Export round-trip asserted in tests (API value == exported cell).
