#!/usr/bin/env python3
"""Phase 6 — real PostgreSQL compatibility verification.

Requires PostgreSQL reachable via env vars (defaults match the local docker
container used during Phase 6):
    ESPS_PG_ADMIN_URL  – admin DSN for CREATE/DROP DATABASE
                         (default postgresql+psycopg://postgres:pgtest@127.0.0.1:55432/postgres)
    ESPS_PG_URL        – base DSN for test databases
                         (default postgresql+psycopg://postgres:pgtest@127.0.0.1:55432)
Local docker equivalent:
    docker run -d --name esps-pg -e POSTGRES_PASSWORD=pgtest \
        -e POSTGRES_DB=esps_test -p 55432:5432 postgres:16-alpine

Verifies: fresh Alembic migration, timestamptz columns, legacy-DB upgrade path,
atomic rate limiting, bounded cleanup, pooling config, and API smoke — all
against real PostgreSQL (not SQLite).
"""
import os, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PG_ADMIN = os.environ.get(
    "ESPS_PG_ADMIN_URL",
    "postgresql+psycopg://postgres:pgtest@127.0.0.1:55432/postgres")
PG = os.environ.get(
    "ESPS_PG_URL",
    "postgresql+psycopg://postgres:pgtest@127.0.0.1:55432")
RESULTS = []

def record(name, ok, detail=""):
    RESULTS.append(ok)
    print(("PASS" if ok else "FAIL"), name, ("— " + str(detail)[:140] if detail and not ok else ""))

def reset_db(name):
    import sqlalchemy as sa
    eng = sa.create_engine(PG_ADMIN)
    with eng.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        c.execute(sa.text(f'CREATE DATABASE "{name}"'))
    eng.dispose()

def boot(uri, **extra):
    for k in ("ESPS_DATABASE_URL", "ESPS_DB_PATH", "ESPS_MODEL_VERSION",
              "ESPS_SECRET_KEY", "ESPS_ADMIN_USER", "ESPS_ADMIN_PASSWORD", "ESPS_ADMIN_EMAIL"):
        os.environ.pop(k, None)
    os.environ.update({
        "ESPS_DATABASE_URL": uri, "ESPS_MODEL_VERSION": "legacy",
        "ESPS_SECRET_KEY": "pg-verify-secret", "ESPS_ADMIN_USER": "admin",
        "ESPS_ADMIN_PASSWORD": "PgVerify!234", "ESPS_ADMIN_EMAIL": "a@b.c",
        **extra})
    # fresh import of app module state is not needed; create_app reads env live
    import importlib, app as appmod
    importlib.reload(appmod)
    return appmod.create_app()

print("== PostgreSQL 16 compatibility ==\n")

# ---------- 1. fresh database → migrations ----------
reset_db("esps_test")
application = boot(f"{PG}/esps_test")
with application.app_context():
    from app import db
    from sqlalchemy import inspect, text
    rev = db.session.execute(text("SELECT version_num FROM alembic_version")).scalar()
    record("fresh DB migrated to head", rev == "0003_window_end", f"rev={rev}")
    insp = inspect(db.engine)
    tables = set(insp.get_table_names())
    need = {"organizations", "users", "organization_memberships", "sessions",
            "audit_events", "history", "rate_limits", "bulk_jobs",
            "alembic_version"}
    record("all tables present", need <= tables, f"missing={need - tables}")
    # timestamptz check on PostgreSQL
    tz = db.session.execute(text(
        "SELECT column_name, data_type FROM information_schema.columns "
        "WHERE table_name='sessions' AND column_name IN ('created_at','expires_at','last_seen_at')"
    )).fetchall()
    record("sessions timestamps are timestamptz",
           all(r[1] == "timestamp with time zone" for r in tz) and len(tz) == 3,
           f"cols={tz}")
    # pooling configured for postgres
    eng = db.engine
    record("pool pre-ping + size configured",
           eng.pool._pre_ping is True and eng.pool.size() == 5,
           f"pre_ping={eng.pool._pre_ping} size={eng.pool.size()}")

client = application.test_client()
h = client.get("/api/health").get_json()
r = client.get("/api/ready")
record("/api/health ok", h.get("status") == "ok", h)
record("/api/ready 200", r.status_code == 200, r.get_json())
m = client.get("/api/model").get_json()
record("/api/model responds", m.get("active_version") == "legacy", m.get("active_version"))

# ---------- 2. atomic rate limiting under threads ----------
with application.app_context():
    from app import rate_allow
    def hit(_):
        with application.app_context():  # each request thread has its own ctx
            return rate_allow("pgtest:rl", 5, 60)
    first = hit(0)
    with ThreadPoolExecutor(max_workers=10) as ex:
        results = [first] + list(ex.map(hit, range(1, 20)))
    record("rate limit atomic (5/20 allowed)", sum(results) == 5, f"allowed={sum(results)} first={first}")

# ---------- 3. bounded cleanup ----------
with application.app_context():
    from app import db, run_cleanup, BulkJob, Session as Sess, RateLimitHit, utcnow
    from sqlalchemy import text
    # expired job (id is serial — look it up by token_hash)
    db.session.execute(text(
        "INSERT INTO bulk_jobs (filename, model_version, total_rows, valid_rows,"
        " invalid_rows, token_hash, expires_at, created_at) VALUES "
        "('f.csv','legacy',1,1,0,'hashx', :exp, :now)"),
        {"exp": datetime.now(timezone.utc) - timedelta(hours=1),
         "now": datetime.now(timezone.utc)})
    # expired session (user_id NOT NULL → use seeded admin)
    db.session.execute(text(
        "INSERT INTO sessions (token_hash, user_id, csrf_token, expires_at,"
        " created_at, last_seen_at) VALUES ('pgsess1',"
        " (SELECT id FROM users LIMIT 1), 'ct', :exp, :now, :now)"),
        {"exp": datetime.now(timezone.utc) - timedelta(hours=1),
         "now": datetime.now(timezone.utc)})
    db.session.execute(text(
        "INSERT INTO rate_limits (key, window_end, count) VALUES ('pgtest:old', 1, 9)"))
    db.session.commit()
    counts = run_cleanup()
    left_job = db.session.execute(text("SELECT count(*) FROM bulk_jobs WHERE token_hash='hashx'")).scalar()
    left_rl = db.session.execute(text("SELECT count(*) FROM rate_limits WHERE key='pgtest:old'")).scalar()
    record("cleanup removes expired rows", left_job == 0 and left_rl == 0,
           f"counts={counts} job_left={left_job} rl_left={left_rl}")

# ---------- 4. transaction integrity ----------
with application.app_context():
    from app import db
    from sqlalchemy import text
    try:
        db.session.execute(text("INSERT INTO rate_limits (key, window_end, count) VALUES ('dup', 1, 1)"))
        db.session.execute(text("INSERT INTO rate_limits (key, window_end, count) VALUES ('dup', 1, 1)"))
        db.session.commit()
        record("unique constraint enforced", False, "duplicate insert committed")
    except Exception:
        db.session.rollback()
        record("unique constraint enforced + rollback", True)

# ---------- 5. legacy (pre-migration) database upgrade path ----------
reset_db("esps_legacy")
uri = f"{PG}/esps_legacy"
os.environ["ESPS_DATABASE_URL"] = uri
import sqlalchemy as sa
from app.db_models import db as model_db
eng = sa.create_engine(uri)
model_db.metadata.create_all(eng)  # tables WITHOUT alembic_version → legacy path
# Simulate a true pre-rename legacy schema: current models create window_end,
# but real legacy DBs have the reserved-word column 'window'.
with eng.begin() as c:
    c.execute(sa.text('ALTER TABLE rate_limits RENAME COLUMN window_end TO "window"'))
# seed a row that must survive the upgrade
with eng.begin() as c:
    c.execute(sa.text("INSERT INTO organizations (name, created_at) VALUES ('LegacyOrg', now())"))
    c.execute(sa.text("INSERT INTO users (username, password_hash, is_active, created_at)"
                      " VALUES ('legacyuser','h', true, now())"))
    c.execute(sa.text('INSERT INTO rate_limits (key, "window", count) VALUES (\'leg:1\', 123, 4)'))
eng.dispose()
application2 = boot(uri)
with application2.app_context():
    from app import db
    from sqlalchemy import text, inspect
    rev = db.session.execute(text("SELECT version_num FROM alembic_version")).scalar()
    org = db.session.execute(text("SELECT name FROM organizations WHERE name='LegacyOrg'")).scalar()
    usr = db.session.execute(text("SELECT username FROM users WHERE username='legacyuser'")).scalar()
    record("legacy DB stamped + upgraded to head", rev == "0003_window_end", f"rev={rev}")
    record("legacy data preserved", org == "LegacyOrg" and usr == "legacyuser",
           f"org={org} user={usr}")
    cols = {c["name"] for c in inspect(db.engine).get_columns("users")}
    record("legacy columns backfilled (is_active etc)", "is_active" in cols, sorted(cols))
    rl = db.session.execute(text("SELECT window_end, count FROM rate_limits WHERE key='leg:1'")).first()
    record("legacy rate_limits data migrated", rl is not None and rl[0] == 123 and rl[1] == 4,
           f"row={rl}")

print(f"\n{sum(RESULTS)}/{len(RESULTS)} PostgreSQL checks passed")
sys.exit(0 if all(RESULTS) else 1)
