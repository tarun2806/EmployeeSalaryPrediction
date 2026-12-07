"""DB-backed fixed-window rate limiting and 429 responses."""
import time

from flask import g, request
from sqlalchemy import text

from .config import LOGIN_MAX_ATTEMPTS, log
from .db_models import db
from .errors import _json_error


def _client_ip():
    """Client IP. X-Forwarded-For is only honored when ProxyFix middleware is
    installed (ESPS_TRUSTED_PROXY), so arbitrary clients cannot spoof it."""
    return request.remote_addr or "unknown"


def _rate_window_end(window_seconds):
    """Epoch second at which the current fixed window closes.

    Stored in rate_limits.window_end so stale rows are identifiable without
    knowing each limiter's window_seconds (limiters use 60s and 300s).
    Named window_end because WINDOW is a reserved word in PostgreSQL."""
    return (int(time.time() // window_seconds) + 1) * window_seconds


def rate_allow(key, limit, window_seconds):
    """DB-backed fixed-window rate limiter, atomic under concurrency.

    Uses INSERT ... ON CONFLICT DO NOTHING followed by a conditional
    UPDATE ... WHERE count < limit, so parallel requests cannot overshoot
    the limit. Fails closed on DB errors.
    """
    wend = _rate_window_end(window_seconds)
    rkey = f"{key}:{wend}"
    try:
        with db.engine.begin() as conn:
            conn.execute(
                text("INSERT INTO rate_limits (key, window_end, count) "
                     "VALUES (:k, :w, 0) ON CONFLICT(key) DO NOTHING"),
                {"k": rkey, "w": wend},
            )
            res = conn.execute(
                text("UPDATE rate_limits SET count = count + 1 "
                     "WHERE key = :k AND count < :lim"),
                {"k": rkey, "lim": limit},
            )
            allowed = res.rowcount == 1
        return allowed
    except Exception:
        log.exception("Rate limiter DB error; failing closed")
        return False


def rate_peek(key, window_seconds):
    """Current count in the active window without consuming a slot."""
    wend = _rate_window_end(window_seconds)
    try:
        with db.engine.begin() as conn:
            row = conn.execute(
                text("SELECT count FROM rate_limits WHERE key = :k"),
                {"k": f"{key}:{wend}"},
            ).first()
        return row[0] if row else 0
    except Exception:
        log.exception("Rate limiter peek failed; failing closed")
        return LOGIN_MAX_ATTEMPTS


def rate_reset_prefix(prefix):
    """Clear all windows for keys starting with prefix (e.g. after success)."""
    try:
        with db.engine.begin() as conn:
            conn.execute(text("DELETE FROM rate_limits WHERE key LIKE :p"),
                         {"p": f"{prefix}%"})
    except Exception:
        db.session.rollback()
        log.exception("Rate limiter reset failed")


def _rate_limited(message, code="RATE_LIMITED", retry_after=60):
    """429 response with Retry-After + a security log line (no PII)."""
    log.warning("Rate limited: ip=%s path=%s code=%s", _client_ip(),
                request.path, code)
    return _json_error(message, 429, code, {"Retry-After": str(retry_after)})


def _rate_subject():
    """Rate-limit identity: user id when a session exists, else client IP."""
    return f"u{g.user.id}" if getattr(g, "user", None) else f"ip:{_client_ip()}"
