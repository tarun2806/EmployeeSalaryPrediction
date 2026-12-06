# Connection & Transaction Management

## Pooling

Configured via `SQLALCHEMY_ENGINE_OPTIONS = engine_options(uri)`:

| Dialect | Settings |
|---|---|
| PostgreSQL | `pool_size=5`, `max_overflow=10`, `pool_timeout=10`, `pool_recycle=1800`, `pool_pre_ping=True` |
| SQLite | `connect_args={"timeout": 30}` (driver busy-timeout) |

Env overrides: `ESPS_DB_POOL_SIZE`, `ESPS_DB_MAX_OVERFLOW`,
`ESPS_DB_POOL_TIMEOUT`, `ESPS_DB_POOL_RECYCLE`.

`pool_pre_ping` issues a cheap `SELECT 1` on checkout so dead connections
(e.g. after a DB failover or idle timeout) are transparently replaced —
disconnect recovery without app-level retry logic.

## Session/transaction discipline

- `db.session` (scoped) is used for ORM work; Flask-SQLAlchemy removes it at
  app-context teardown — no cross-request leakage.
- `audit()` wraps its write in try/except + `rollback()` — an audit failure
  cannot poison the request transaction or leak a session.
- `_resolve_session`, login, bulk-job create/delete, scenario all
  `commit()` explicitly; failures roll back via session teardown.
- Raw-SQL paths (`rate_allow`, `rate_peek`, `rate_reset_prefix`,
  `run_cleanup`, `_migrate_schema`) use `db.engine.begin()` — an
  autobegun/committed-or-rolled-back connection per call; no session state.
- Errors never expose DB exceptions: public handlers return generic
  `_json_error` payloads; details go to `log.exception` (server-side only).

## Concurrency verification

- `test_rate_limit_atomic_under_threads`: 20 threads × `rate_allow` on one
  key → exactly `limit` successes.
- `BULK_SEM` (`threading.BoundedSemaphore(BULK_CONCURRENCY=4)`) caps
  concurrent bulk jobs → 503 BUSY instead of queueing unbounded work.
- `_METRICS_LOCK` guards counters; `_LAST_JOB_SWEEP` throttle is a single
  float write (benign race — worst case one extra sweep).

## Known limits (documented, not bugs)

- SQLite serializes writers; under heavy concurrent write load (many bulk
  jobs + login attempts) expect `database is locked` retries absorbed by the
  30s timeout. Production should use PostgreSQL.
- Flask's threaded dev server / typical WSGI workers each hold their own
  engine pool — size `pool_size` accordingly for multi-worker deploys.
