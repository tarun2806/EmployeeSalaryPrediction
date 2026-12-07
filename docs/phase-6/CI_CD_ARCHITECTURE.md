# CI/CD Architecture

Three workflows under `.github/workflows/`, all with `permissions: contents: read`
and triggers on every `push` and on `pull_request` (all branches — feature
branches get CI validation before any merge decision). **No workflow deploys
or publishes anything** — release remains a manual, approved step.

## Workflow map

| Workflow | File | Jobs | Purpose |
|---|---|---|---|
| `ci` | `ci.yml` | `backend-tests`, `postgres-tests` | Lint-level import check, artifact integrity, fresh-migration check, full pytest, real PostgreSQL 16 compatibility |
| `e2e` | `e2e.yml` | `playwright` | Chromium install, Phase 5 E2E suite, IndexedDB isolation suite, report artifact on failure |
| `security` | `security.yml` | `test`, `sast`, `dependency-audit`, `model-artifact-integrity`, `secret-scan` | pytest, Bandit, pip-audit, manifest verification, Gitleaks |

## Pipeline flow (per push/PR)

```
checkout → setup-python 3.12 (pip cache) → install requirements-dev.txt
  ├─ ci: import check → verify_artifacts.py → alembic head assert → pytest
  │     └─ postgres job: postgres:16-alpine service → e2e/pg_compat.py
  ├─ e2e: playwright install chromium → run_phase5.py → profile_isolation.py
  └─ security: pytest (dup of ci, kept for branch-protection granularity)
               bandit -ll → pip-audit → verify_artifacts.py → gitleaks
```

## Design decisions

- **Python 3.12 pinned** — oldest fully-supported runtime matching local
  development (local runs 3.14; sklearn 1.8/numpy 2.5 support both).
- **PostgreSQL tested in CI**, not just locally: `postgres:16-alpine` service
  container; `e2e/pg_compat.py` is env-driven (`ESPS_PG_ADMIN_URL`,
  `ESPS_PG_URL`) so the same script runs against docker locally or the CI
  service. It creates/drops its own throwaway databases.
- **E2E spawns its own app instance** on a free port via `create_app()` —
  no dependency on deployed services, no secrets needed.
- **Artifact verification runs without app import** (`scripts/verify_artifacts.py`)
  so it works in a bare CI job; it now also verifies the detached signature
  when `SHA256SUMS.sig` + `release.pub` are present (fail closed).
- **Least privilege**: `contents: read` only; no `pull_request_target`, no
  secrets referenced, no deployment steps. Third-party action
  (`gitleaks/gitleaks-action@v2`) is tag-pinned; recommend SHA-pinning before
  first production release (see GITHUB_ACTIONS_GUIDE.md).
- **Caching**: `cache: pip` on setup-python for both ci and e2e.

## What CI does NOT do (by design)

- No push to registries, no deploy jobs, no release creation.
- No production secrets are referenced anywhere in workflows.
- PRs from forks get no secrets (none are defined) and read-only token.

## Local validation performed

- `e2e/pg_compat.py` against dockerized postgres:16 — **14/14 pass**
  (fresh migrate, timestamptz, pooling, health/ready/model, atomic rate
  limit, cleanup, constraints+rollback, legacy upgrade + data preserved,
  `rate_limits` migration).
- Workflow YAML is syntactically valid; job steps mirror commands verified
  locally. First real CI run will occur on push — results pending external
  approval (no push performed in this phase).
