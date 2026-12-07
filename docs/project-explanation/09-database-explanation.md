# 09 — Database & Data Management

## Technology & configuration

- **ORM:** Flask-SQLAlchemy 3.1 (`app/db_models.py`) — `db = SQLAlchemy()`.
- **URI resolution** (`db_models.database_uri()`): `ESPS_DATABASE_URL` > `ESPS_DB_PATH` > `VERCEL`→`/tmp/history.db` > repo `history.db`.
- **Dialects:** SQLite (default/dev) and PostgreSQL (production, `psycopg[binary]` driver). `is_postgres()` branches dialect-specific DDL.
- **Engine options:** pool size/overflow/recycle/timeout via `ESPS_DB_POOL_*`; `pool_pre_ping` enabled (verified by pg_compat).

## Tables (`app/db_models.py`)

| Table | Class | Key columns | Notes |
|---|---|---|---|
| `organizations` | `Organization` | id, name (unique), created_at | Tenants |
| `users` | `User` | id, username (unique, idx), password_hash, is_active, last_login_at | werkzeug password hashing |
| `organization_memberships` | `OrganizationMembership` | id, user_id→users, organization_id→organizations, role (default HR_VIEWER) | RBAC join |
| `sessions` | `Session` | token_hash (PK, sha256), user_id, organization_id, csrf_token, expires_at (idx), last_seen_at, ip, user_agent | DB-backed sessions |
| `audit_events` | `AuditEvent` | id, timestamp (idx), user_id, username, organization_id (idx), action (idx), detail, ip | Append-only audit |
| `history` | `PredictionHistory` | id, name, salary, risk_score, timestamp, user_id, kind, organization_id | **Schema present; no route reads/writes it** (verified dead table) |
| `rate_limits` | `RateLimitHit` | key (PK), window_end (idx), count | Fixed-window counters |
| `bulk_jobs` | `BulkJob` | id, filename, created_at (idx), model_version, total/valid/invalid_rows, results/errors/scenario/summary_json (Text), organization_id, created_by, token_hash (unique idx), expires_at (idx) | Ephemeral bulk jobs |

## Migrations

- **Tool:** Alembic (`alembic.ini` → `script_location = migrations`).
- **env.py** imports `app.db_models` only — deliberately NOT `app.main` — so migrations run without the Flask app.
- **Head:** `0003_window_end` (verified `alembic heads`).
- **Versions:** `9383594ef845` baseline → `0002_tz_aware_timestamps` → `0003_window_end` (renames `rate_limits.window`→`window_end`).
- **Legacy path:** `schema._migrate_schema` handles pre-Alembic DBs (stamps baseline, runs column renames/backfills, migrates legacy users into default org).

## Transactions & scoping

- `org_query(Model)` (`security.py`) injects `organization_id == session org` for tenant isolation; `get_org_resource` enforces per-resource org checks.
- `_bounded_delete` (`maintenance.py`) deletes expired rows in batches (`ESPS_CLEANUP_*_BATCH`) to avoid long locks.

## Retention & cleanup

`run_cleanup()` + `_sweep_expired_jobs()` (opportunistic, throttled by `_LAST_JOB_SWEEP`/`JOB_SWEEP_INTERVAL`; CLI `python -m app sweep`):
- `sessions` past `expires_at` or idle timeout (`ESPS_SESSION_IDLE_MINUTES`)
- `rate_limits` windows older than `ESPS_RATE_RETENTION_SECONDS` (3600s)
- `bulk_jobs` past `expires_at` (`ESPS_BULK_JOB_TTL_MINUTES` = 30 min default)
- `audit_events` older than `ESPS_AUDIT_RETENTION_DAYS`

## SQLite vs PostgreSQL

| Aspect | SQLite | PostgreSQL |
|---|---|---|
| Dialect | default | `ESPS_DATABASE_URL=postgresql+psycopg://...` |
| Types | `DateTime` naive→`_ensure_model_columns`/migration adds tz | native `timestamptz` (migration `0002`) |
| Concurrency | single-writer; fine for demo | row locks, pool |
| Persistence | file `history.db` (repo) or `/tmp` (Vercel) | durable |

## Vercel / demo deployment data behavior — honest assessment

- `VERCEL` env → `default_db_path()` returns `/tmp/history.db` (`db_models.py:46`).
- **`/tmp` is ephemeral**: wiped on every cold start/redeploy/instance recycle.
- **Consequences:** sessions don't survive restarts (users re-login), bulk jobs vanish (tokens 404), audit events lost, rate-limit counters reset.
- **Acceptable for demo?** Yes for anonymous predict + single-session flows. **Not acceptable for:** multi-user org workflows, audit trails, persistent bulk-job history.
- The app logs a loud `PRODUCTION WARNING` when it detects this (`config._validate_config`) — by design, not hidden.
- **No mandatory Neon/Supabase needed for the demo** — but `ESPS_DATABASE_URL` is the single env var that upgrades it to persistent Postgres later.

## Server-side vs browser-local data

- **Server-side (DB):** users, orgs, memberships, sessions, audit events, bulk jobs, rate-limit counters.
- **Browser-local only:** anonymous prediction history in **IndexedDB** (`static/history.js`) — never touches the server; survives reload, per-browser, cleared with site data.
- **`history` table:** exists for schema compatibility but is currently unused by any route (verified).
