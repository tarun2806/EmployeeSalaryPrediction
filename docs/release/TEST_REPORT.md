# Final Test Report — Phase 6

All counts are exact, from runs executed in this phase on the final tree.
Environment: macOS 26.7.3 x86_64, Python 3.14.0, local `.venv`.

## Backend — pytest

```
.venv/bin/python -m pytest tests/ -q
232 collected, 232 passed, 0 failed, 0 skipped — 604 warnings, ~110–133 s
```

Warnings are pre-existing deprecations (SQLAlchemy datetime adapter,
`datetime.utcnow`, sklearn feature-name warnings) — none introduced by
Phase 6 changes. Coverage by file includes: admin auth, bulk plan/process/
export, history RBAC, India inference, ML reliability, models, phase2/4,
predict, public security, salary correctness, security hardening.

Note: an intermediate run showed 49 `MODELS_UNAVAILABLE` failures caused by
`models/registry.json`/`SHA256SUMS` churn during artifact-signing work
(registry briefly reverted by a test `git checkout`, then restored). After
stabilization + 3 stale Alembic-head assertions updated to `0003_window_end`,
the suite is fully green — verified twice (full run + file-scoped rerun).

## Frontend / browser E2E — Playwright (Chromium)

| Suite | Result |
|---|---|
| `e2e/run_e2e.py` | **20/20 PASS** — dashboard, nav keyboard/aria, predict, model info, bulk upload→results, scenario+period toggle+API consistency, export links, history persist/delete, invalid-columns surfaced, responsive ×7 viewports (320–1920), a11y landmarks, zero JS errors |
| `e2e/profile_isolation.py` | **11/11 PASS** — two-profile IndexedDB isolation + in-memory fallback notice |

## PostgreSQL compatibility — `e2e/pg_compat.py`

Real PostgreSQL 16 (docker `postgres:16-alpine`, port 55432):
**14/14 PASS** — fresh migrate to head, all tables, timestamptz columns,
pool config, health/ready/model endpoints, atomic rate limit under
concurrency, bounded cleanup, constraint+rollback, legacy-DB upgrade with
data preservation, `rate_limits` window→window_end migration.

Script is env-driven (`ESPS_PG_ADMIN_URL`, `ESPS_PG_URL`) and is wired into
CI as the `postgres-tests` job against a `postgres:16-alpine` service.

## Security scans

| Tool | Command | Result |
|---|---|---|
| Bandit 1.9.4 | `bandit -r app/main.py ml/ scripts/ -ll` | 0 high; 2 medium — both reviewed, accepted false positives (see SECURITY_AUDIT.md) |
| pip-audit 2.10.1 | `-r requirements.txt` | **No known vulnerabilities** |
| pip-audit | `-r requirements-dev.txt` | **No known vulnerabilities** |
| Gitleaks | CI workflow (`security.yml`) | configured; runs on push (first run pending — no push performed) |
| Artifact integrity | `python scripts/verify_artifacts.py models` | **OK — 24 artifacts verified**; signature path implemented (unsigned bundle currently) |
| Tamper test | manual (Phase 6) | appended byte → checksum mismatch detected; incomplete sig bundle → fail closed |

## Migration validation

- Fresh SQLite DB → `alembic upgrade head` → head `0003_window_end`
  (asserted in CI `ci.yml` and `tests/test_backend.py`).
- Legacy simulated DBs → stamped + upgraded, data preserved
  (`test_backend.py`, `pg_compat.py` on real PG).
- Idempotent second boot verified.

## Performance benchmark — `e2e/bench_perf.py`

| Metric | Result |
|---|---|
| Warmup `/api/model` | 7.38 s (range observed 2.4–7.4 s) |
| Predict p50 / p95 / max (n=50) | 18.2 / 19.9 / 679 ms |
| 48 concurrent predicts | 0.99 s wall, all OK |
| Bulk 5,000 rows | 11.49 s (prior baseline ~8.7 s — variance) |
| CSV export | 0.07 s |
| XLSX export | 1.42 s |
| RSS | ~235 MB warm, ~249 MB post-bulk |

Full table + caveats: PERFORMANCE_AND_CAPACITY_REPORT.md.

## Build / deploy checks

- Import check: `app`, `app.db_models`, `app.salary_utils`, `ml.india_infer`,
  `ml.india_pipeline` import cleanly (mirrored in CI).
- `gunicorn --check-config` equivalent: config file parses; `app:app`
  importable (module-level `create_app()`).
- `vercel.json` unchanged — documented as non-production target.
- No Dockerfile exists; containerization documented as optional, not built.

## Not run (external dependency)

- GitHub Actions first execution (requires push — not performed).
- Gitleaks real scan (CI-only; no local binary run).
- Managed-PostgreSQL backup/restore drill (no production infra exists).
- Load test against deployed host (no deployment exists).
