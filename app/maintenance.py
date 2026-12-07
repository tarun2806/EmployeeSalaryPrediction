"""Bounded cleanup of ephemeral state + request metrics.

Covers expired bulk jobs, stale sessions, old rate-limit windows and audit
retention. All deletes are batched (``_bounded_delete``) so a scheduler run
or opportunistic sweep can never lock a table. ``run_cleanup`` never raises.
"""
import threading
import time
from datetime import timedelta

from sqlalchemy import text

from .config import (AUDIT_RETENTION_DAYS, CLEANUP_JOB_BATCH,
                     CLEANUP_RATE_BATCH, CLEANUP_SESSION_BATCH,
                     RATE_LIMIT_RETENTION_SECONDS, SESSION_IDLE_MINUTES, log)
from .db_models import db, utcnow

_METRICS = {"requests": 0, "errors_5xx": 0, "rate_limited": 0,
            "bulk_jobs_created": 0, "db_cleanup_deleted": 0,
            "started_at": time.time()}
_METRICS_LOCK = threading.Lock()


def _metric_inc(key, n=1):
    with _METRICS_LOCK:
        _METRICS[key] = _METRICS.get(key, 0) + n


def _bounded_delete(conn, table, pk_col, where_sql, params):
    """DELETE bounded to `limit` rows via an IN-subquery — works on both
    SQLite and PostgreSQL (neither supports DELETE ... LIMIT portably)."""
    limit = params.pop("_limit")
    # table/pk_col/where_sql are internal literals, never user input;
    # all values are bound parameters (bandit B608 reviewed: false positive).
    sql = (f"DELETE FROM {table} WHERE {pk_col} IN "  # nosec B608
           f"(SELECT {pk_col} FROM {table} WHERE {where_sql} LIMIT :_lim)")
    params["_lim"] = limit
    return conn.execute(text(sql), params).rowcount


def run_cleanup(job_batch=CLEANUP_JOB_BATCH, session_batch=CLEANUP_SESSION_BATCH,
                rate_batch=CLEANUP_RATE_BATCH):
    """Bounded, idempotent cleanup of ephemeral state. Safe to run from a
    scheduler (cron / `python -m app sweep`) or opportunistically.

    Returns per-table delete counts for monitoring. Never raises — cleanup
    failure must not break requests; errors are logged and counted."""
    now = utcnow()
    counts = {"bulk_jobs": 0, "sessions": 0, "rate_limits": 0, "audit_events": 0}
    try:
        with db.engine.begin() as conn:
            counts["bulk_jobs"] = _bounded_delete(
                conn, "bulk_jobs", "id",
                "expires_at IS NOT NULL AND expires_at < :now",
                {"now": now, "_limit": job_batch})
            idle_cutoff = now - timedelta(minutes=SESSION_IDLE_MINUTES * 2)
            counts["sessions"] = _bounded_delete(
                conn, "sessions", "token_hash",
                "expires_at < :now OR last_seen_at < :idle",
                {"now": now, "idle": idle_cutoff, "_limit": session_batch})
            cutoff = int(time.time()) - RATE_LIMIT_RETENTION_SECONDS
            counts["rate_limits"] = _bounded_delete(
                conn, "rate_limits", "key", "window_end < :cut",
                {"cut": cutoff, "_limit": rate_batch})
            if AUDIT_RETENTION_DAYS > 0:
                audit_cut = now - timedelta(days=AUDIT_RETENTION_DAYS)
                counts["audit_events"] = _bounded_delete(
                    conn, "audit_events", "id", "timestamp < :cut",
                    {"cut": audit_cut, "_limit": 1000})
        total = sum(counts.values())
        if total:
            _metric_inc("db_cleanup_deleted", total)
            log.info("DB cleanup removed rows: %s", counts)
    except Exception:
        log.exception("DB cleanup failed")
    return counts


def _sweep_expired_jobs():
    """Backwards-compatible wrapper: bounded expired-job cleanup."""
    try:
        n = run_cleanup(job_batch=CLEANUP_JOB_BATCH, session_batch=0,
                        rate_batch=0)["bulk_jobs"]
        if n:
            log.info("Swept %d expired bulk jobs", n)
    except Exception:
        log.exception("Expired bulk-job sweep failed")


_LAST_JOB_SWEEP = [0.0]
JOB_SWEEP_INTERVAL = 60.0


def _maybe_sweep_jobs():
    """Bounded opportunistic cleanup: at most one sweep per
    JOB_SWEEP_INTERVAL seconds, triggered by API traffic. The authoritative
    cleanup path is the scheduled `python -m app sweep` task — this only
    keeps abandoned jobs from accumulating between scheduled runs."""
    now = time.time()
    if now - _LAST_JOB_SWEEP[0] < JOB_SWEEP_INTERVAL:
        return
    _LAST_JOB_SWEEP[0] = now
    _sweep_expired_jobs()
