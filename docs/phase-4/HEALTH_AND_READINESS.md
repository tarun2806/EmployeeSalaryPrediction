# Health & Readiness

## `/api/health` (GET, public)

Unchanged shape for compatibility:

```json
{"status": "ok|degraded|error", "models_loaded": true, "db_ok": true}
```

- `db_ok`: `SELECT 1` succeeds.
- `models_loaded`: `load_all()` succeeded at least once (cached).
- Exceptions → `{"status": "error"}` 500, details only in server logs.
- No paths, versions internals beyond booleans, or stack traces.

## `/api/ready` (GET, public)

Dependency readiness — returns 200 only when ALL checks pass, else 503:

```json
{"status": "ready|not_ready",
 "checks": {"database": true, "schema": true, "model_artifacts": true}}
```

- `database`: `SELECT 1`.
- `schema`: `alembic_version` table exists (migrations applied).
- `model_artifacts`: `load_all()` — verifies manifest checksums and loads
  pickles; cached so repeat probes are cheap.

Use for load-balancer/uptime checks; `/api/health` for "is the process
alive". Neither endpoint exposes internals usable for enumeration (booleans
only, no error detail, no paths).

## `/api/admin/metrics` (GET, HR_ADMIN+)

Aggregate operational counters — see OBSERVABILITY_AND_LOGGING.md.

## Session/auth interaction

`/api/health` and `/api/auth/login` bypass session resolution
(`_load_session` whitelist); `/api/ready` currently resolves sessions like
other API routes — anonymous callers simply get `g.user=None`, which is
fine since the endpoint needs no identity.

## Failure modes verified

- DB down → `db_ok:false`/`database:false` → degraded/not_ready (no 500
  leak of exception text).
- Model artifacts corrupted → manifest verification raises inside
  `load_all()` → `model_artifacts:false`, `/api/predict` returns
  503 MODELS_UNAVAILABLE.
- Schema missing → `schema:false`.
