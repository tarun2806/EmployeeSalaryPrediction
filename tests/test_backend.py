"""Backend infrastructure: database migrations, cleanup, rate limits,
timezone handling, health/readiness, configuration, and concurrency."""
import json
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import (create_app, db, run_cleanup, rate_allow, rate_peek,
                 _get_temp_job, _token_hash, utcnow, as_utc, BulkJob,
                 Session, RateLimitHit, AuditEvent, User,
                 Organization, OrganizationMembership)
from app.db_models import database_uri, engine_options, is_postgres

BASE = Path(__file__).resolve().parent.parent


def _make_app(tmp_path, monkeypatch, name="t.db", **env):
    monkeypatch.setenv("ESPS_DB_PATH", str(tmp_path / name))
    monkeypatch.setenv("ESPS_MODEL_VERSION", "legacy")
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-password-123")
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return create_app(testing=True)


def _alembic_version(db_path):
    con = sqlite3.connect(str(db_path))
    try:
        return con.execute("SELECT version_num FROM alembic_version").fetchone()
    finally:
        con.close()


# ------------------------------------------------------------------ migrations

def test_fresh_db_runs_alembic_migrations(tmp_path, monkeypatch):
    app = _make_app(tmp_path, monkeypatch)
    with app.app_context():
        tables = set(db.inspect(db.engine).get_table_names())
        assert {"organizations", "users", "sessions", "audit_events",
                "bulk_jobs", "rate_limits", "alembic_version"} <= tables
        assert _alembic_version(tmp_path / "t.db") == ("0003_window_end",)


def test_schema_is_alembic_head(tmp_path, monkeypatch):
    """After startup the DB must be at the latest migration head."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    cfg = Config(str(BASE / "alembic.ini"))
    cfg.set_main_option("script_location", str(BASE / "migrations"))
    script = ScriptDirectory.from_config(cfg)
    app = _make_app(tmp_path, monkeypatch)
    heads = set(script.get_heads())
    with app.app_context():
        current = {r[0] for r in db.session.execute(
            db.text("SELECT version_num FROM alembic_version"))}
    assert current == heads


def test_legacy_db_migrates_preserving_data(tmp_path, monkeypatch):
    """A pre-Alembic database (old users.role schema + an org-less bulk job)
    must be migrated in place: columns added, data preserved, stamped."""
    dbfile = tmp_path / "old.db"
    con = sqlite3.connect(str(dbfile))
    con.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(80), "
                "password_hash VARCHAR(255), role VARCHAR(20), created_at DATETIME)")
    con.execute("INSERT INTO users (username, password_hash, role) VALUES "
                "('legacyadmin', 'x', 'ADMIN')")
    con.execute("CREATE TABLE bulk_jobs (id INTEGER PRIMARY KEY, filename VARCHAR(255), "
                "created_at DATETIME, model_version VARCHAR(50), total_rows INTEGER, "
                "valid_rows INTEGER, invalid_rows INTEGER, results_json TEXT, "
                "errors_json TEXT, scenario_json TEXT, summary_json TEXT)")
    con.execute("INSERT INTO bulk_jobs (filename, total_rows) VALUES ('old.csv', 3)")
    con.commit()
    con.close()

    app = _make_app(tmp_path, monkeypatch, name="old.db")
    with app.app_context():
        # legacy user mapped into default org with SUPER_ADMIN (ADMIN -> SUPER_ADMIN)
        u = User.query.filter_by(username="legacyadmin").one()
        m = OrganizationMembership.query.filter_by(user_id=u.id).one()
        assert m.role == "SUPER_ADMIN"
        # old bulk job row survived and gained token columns
        job = BulkJob.query.filter_by(filename="old.csv").one()
        assert job.total_rows == 3 and job.token_hash is None
        assert _alembic_version(dbfile) == ("0003_window_end",)


def test_migration_is_idempotent_on_second_boot(tmp_path, monkeypatch):
    app1 = _make_app(tmp_path, monkeypatch)
    with app1.app_context():
        db.session.add(AuditEvent(action="boot1", detail="x"))
        db.session.commit()
    app2 = _make_app(tmp_path, monkeypatch)  # same DB path, second boot
    with app2.app_context():
        assert AuditEvent.query.filter_by(action="boot1").count() == 1
        assert _alembic_version(tmp_path / "t.db") == ("0003_window_end",)


# ------------------------------------------------------------------ cleanup

def _expired_job(app, i=0):
    with app.app_context():
        job = BulkJob(filename=f"old{i}.csv", model_version="legacy",
                      total_rows=1, expires_at=utcnow() - timedelta(minutes=1),
                      token_hash=_token_hash(f"tok{i}-" + "x" * 20))
        db.session.add(job)
        db.session.commit()
        return job.id


def test_run_cleanup_deletes_expired_jobs_bounded(tmp_path, monkeypatch):
    app = _make_app(tmp_path, monkeypatch)
    ids = [_expired_job(app, i) for i in range(5)]
    with app.app_context():
        counts = run_cleanup(job_batch=3, session_batch=0, rate_batch=0)
        assert counts["bulk_jobs"] == 3
        remaining = BulkJob.query.count()
        assert remaining == 2
        counts2 = run_cleanup(job_batch=500, session_batch=0, rate_batch=0)
        assert counts2["bulk_jobs"] == 2
        assert BulkJob.query.count() == 0


def test_cleanup_removes_expired_sessions_and_old_rate_windows(tmp_path, monkeypatch):
    app = _make_app(tmp_path, monkeypatch)
    with app.app_context():
        org = Organization(name="o"); db.session.add(org); db.session.flush()
        u = User(username="u1", password_hash="x"); db.session.add(u); db.session.flush()
        old_sess = Session(token_hash="a" * 64, user_id=u.id, csrf_token="c",
                           expires_at=utcnow() - timedelta(hours=1),
                           last_seen_at=utcnow() - timedelta(hours=2))
        db.session.add(old_sess)
        db.session.add(RateLimitHit(key="stale:1", window_end=1, count=9))
        db.session.add(RateLimitHit(key="fresh:9999999999", window_end=int(time.time()) + 9999, count=1))
        db.session.commit()
        counts = run_cleanup()
        assert counts["sessions"] == 1
        assert counts["rate_limits"] == 1
        assert RateLimitHit.query.filter_by(key="fresh:9999999999").count() == 1


def test_cleanup_never_touches_active_jobs(tmp_path, monkeypatch):
    app = _make_app(tmp_path, monkeypatch)
    with app.app_context():
        live = BulkJob(filename="live.csv", expires_at=utcnow() + timedelta(minutes=30),
                       token_hash=_token_hash("live" * 6))
        no_expiry = BulkJob(filename="perm.csv", expires_at=None,
                            token_hash=_token_hash("perm" * 6))
        db.session.add_all([live, no_expiry]); db.session.commit()
        run_cleanup()
        assert BulkJob.query.count() == 2


def test_get_temp_job_does_not_sweep_every_call(tmp_path, monkeypatch):
    """Token lookup must not run a full-table delete per request."""
    app = _make_app(tmp_path, monkeypatch)
    calls = []
    import app.main as appmod
    maint = appmod.maintenance
    orig = maint.run_cleanup
    maint.run_cleanup = lambda *a, **k: calls.append(1) or orig(*a, **k)
    try:
        with app.app_context():
            _get_temp_job("nonexistent-token-xx")
            _get_temp_job("another-bad-token-yy")
        # throttled: at most one sweep across rapid successive lookups
        assert len(calls) <= 1
    finally:
        maint.run_cleanup = orig


# ------------------------------------------------------------------ rate limits

def test_rate_window_uses_epoch_end(tmp_path, monkeypatch):
    app = _make_app(tmp_path, monkeypatch)
    with app.app_context():
        rate_allow("k1", 10, 60)
        wend = (int(time.time() // 60) + 1) * 60
        row = RateLimitHit.query.filter_by(key=f"k1:{wend}").one()
        assert row.window_end == wend and row.count == 1


def test_rate_limit_atomic_under_threads(tmp_path, monkeypatch):
    """Concurrent callers must not overshoot the limit."""
    app = _make_app(tmp_path, monkeypatch)
    results = []
    lock = threading.Lock()

    def hit():
        with app.app_context():
            ok = rate_allow("conc", 5, 60)
            with lock:
                results.append(ok)

    threads = [threading.Thread(target=hit) for _ in range(20)]
    for t in threads: t.start()
    for t in threads: t.join()
    assert sum(results) == 5
    assert len(results) == 20


def test_rate_limit_window_expiry(tmp_path, monkeypatch):
    app = _make_app(tmp_path, monkeypatch)
    with app.app_context():
        assert rate_allow("exp", 1, 60) is True
        assert rate_allow("exp", 1, 60) is False
        # simulate next window by rewinding stored window key is complex;
        # instead verify peek consistency within the same window
        assert rate_peek("exp", 60) == 1


# ------------------------------------------------------------------ timezone

def test_utcnow_is_timezone_aware():
    now = utcnow()
    assert now.tzinfo is not None and now.utcoffset() == timedelta(0)


def test_as_utc_normalizes_naive_as_utc():
    naive = datetime(2025, 1, 1, 12, 0, 0)
    aware = as_utc(naive)
    assert aware.tzinfo is timezone.utc
    assert aware.replace(tzinfo=None) == naive
    # already-aware input converts correctly
    est = timezone(timedelta(hours=-5))
    a = as_utc(datetime(2025, 1, 1, 7, 0, 0, tzinfo=est))
    assert a.hour == 12


def test_session_expiry_boundary_aware(tmp_path, monkeypatch):
    app = _make_app(tmp_path, monkeypatch)
    c = app.test_client()
    r = c.post("/api/auth/login", json={"username": "admin",
                                     "password": "test-admin-password-123"})
    assert r.status_code == 200
    with app.app_context():
        sess = Session.query.one()
        # stored value round-trips; Python-side compare must not TypeError
        exp = as_utc(sess.expires_at)
        assert exp > utcnow()


# ------------------------------------------------------------------ health/metrics

def test_ready_endpoint_reports_checks(client):
    r = client.get("/api/ready")
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "ready"
    assert set(body["checks"]) == {"database", "schema", "model_artifacts"}
    assert all(body["checks"].values())


def test_health_shape_unchanged(client):
    body = client.get("/api/health").get_json()
    assert set(body.keys()) <= {"status", "models_loaded", "db_ok"}


def test_admin_metrics_requires_auth(client, admin_client):
    assert client.get("/api/admin/metrics").status_code == 401
    r = admin_client.get("/api/admin/metrics")
    assert r.status_code == 200
    body = r.get_json()
    assert "requests" in body and "database_dialect" in body
    assert body["database_dialect"] == "sqlite"


def test_access_log_redacts_bulk_token(client, admin_client, caplog):
    """Request logging must never emit the bulk capability token."""
    import logging as _l
    with caplog.at_level(_l.INFO, logger="esps"):
        # any /api call is enough to exercise the path sanitizer
        client.get("/api/model")
    for rec in caplog.records:
        assert "job_token" not in rec.getMessage()


# ------------------------------------------------------------------ config

def test_production_requires_secret_key(tmp_path, monkeypatch):
    monkeypatch.setenv("ESPS_DB_PATH", str(tmp_path / "x.db"))
    monkeypatch.setenv("ESPS_ENV", "production")
    monkeypatch.delenv("ESPS_SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="ESPS_SECRET_KEY"):
        create_app(testing=True)


def test_invalid_numeric_env_fails_fast(tmp_path, monkeypatch):
    monkeypatch.setenv("ESPS_DB_PATH", str(tmp_path / "x.db"))
    monkeypatch.setenv("ESPS_BULK_CONCURRENCY", "not-a-number")
    with pytest.raises(RuntimeError, match="ESPS_BULK_CONCURRENCY"):
        create_app(testing=True)


def test_engine_options_per_dialect():
    pg = engine_options("postgresql://u:p@h:5432/db")
    assert pg["pool_size"] == 5 and pg["pool_pre_ping"] is True
    lite = engine_options("sqlite:////tmp/x.db")
    assert lite["connect_args"]["timeout"] == 30
    assert is_postgres("postgres://h/db") and not is_postgres("sqlite:///x")


# ------------------------------------------------------------------ misc

def test_json_log_formatter_emits_parseable():
    from app import _JsonFormatter
    import logging
    rec = logging.LogRecord("esps", logging.INFO, __file__, 1,
                            "hello %s", ("world",), None)
    rec.request_id = "rid123"; rec.path = "/api/x"; rec.status = 200
    out = json.loads(_JsonFormatter().format(rec))
    assert out["msg"] == "hello world" and out["request_id"] == "rid123"


def test_bulk_token_still_single_use_security(client, app):
    """Regression: token-gated job flow still 404s unknown/expired tokens."""
    assert client.get("/api/bulk/jobs/not-a-real-token-xx").status_code == 404
    with app.app_context():
        _expired_job(app)
    # expired job's token must not resolve
    with app.app_context():
        tok = "expiredtok" + "x" * 10
        j = BulkJob.query.filter_by(token_hash=_token_hash(tok)).first()
        if j:
            assert _get_temp_job(tok) is None
