# Phase 4 Test Report

## New tests — `tests/test_backend.py` (23 tests)

**Migrations**
- `test_fresh_db_runs_alembic_migrations` — empty DB → all tables +
  `alembic_version=0002_tz_aware`.
- `test_schema_is_alembic_head` — post-boot revision equals script head.
- `test_legacy_db_migrates_preserving_data` — simulated pre-Alembic
  `users(role)` + column-poor `bulk_jobs`: columns added, `is_active`
  backfilled, `ADMIN`→`SUPER_ADMIN` membership mapped, rows preserved.
- `test_migration_is_idempotent_on_second_boot`.

**Cleanup**
- `test_run_cleanup_deletes_expired_jobs_bounded` — batch cap respected,
  remainder cleaned on next run.
- `test_cleanup_removes_expired_sessions_and_old_rate_windows`.
- `test_cleanup_never_touches_active_jobs` — live + NULL-expiry jobs survive.
- `test_get_temp_job_does_not_sweep_every_call` — throttled, ≤1 sweep per
  interval (regression for the old per-lookup DELETE).

**Rate limits**
- `test_rate_window_uses_epoch_end`.
- `test_rate_limit_atomic_under_threads` — 20 threads, limit 5 → exactly 5.
- `test_rate_limit_window_expiry` — same-window consistency.

**Timezone**
- `test_utcnow_is_timezone_aware`, `test_as_utc_normalizes_naive_as_utc`
  (incl. UTC-offset conversion), `test_session_expiry_boundary_aware`.

**Health/metrics/logging**
- `test_ready_endpoint_reports_checks`, `test_health_shape_unchanged`,
  `test_admin_metrics_requires_auth`, `test_access_log_redacts_bulk_token`,
  `test_json_log_formatter_emits_parseable`.

**Config**
- `test_production_requires_secret_key`, `test_invalid_numeric_env_fails_fast`,
  `test_engine_options_per_dialect`.

**Regression**
- `test_bulk_token_still_single_use_security`.

## Manual/CLI verification

- `python -m app sweep` → prints per-table delete counts (verified).
- Fresh boot, legacy-DB boot (`/tmp/legacy_hist.db` copy of dev DB) →
  stamped + migrated, existing admin user intact.
- Performance probe: predict p50≈18ms; bulk 5,000 rows ≈8.7s; XLSX export
  ≈1.3s.

## Full suite

`pytest tests/ -q` → **232 passed, 0 failed, 0 skipped** in ~99s
(209 Phase-3 + 23 new). Warnings: 597 — deprecation notices only
(`datetime.utcnow` in *test* code, sqlite3 datetime-adapter notice,
sklearn feature-name notices, alembic config notice — all cosmetic).

All Phase 1–3 tests pass unchanged; no assertions weakened.
