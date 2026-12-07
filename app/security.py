"""Tenancy, authentication, RBAC, CSRF enforcement, and audit logging."""
import hashlib
import hmac
import json
from datetime import timedelta
from functools import wraps

from flask import g, request

from .config import ROLE_RANK, SESSION_COOKIE, SESSION_IDLE_MINUTES, log
from .db_models import (AuditEvent, OrganizationMembership, Session, User,
                        as_utc, db, utcnow)
from .errors import _json_error
from .ratelimit import _client_ip


def audit(action, detail=None, user=None, organization_id=None):
    """Write an audit event. Never include passwords/tokens/PII in detail."""
    try:
        u = user if user is not None else getattr(g, "user", None)
        db.session.add(AuditEvent(
            user_id=u.id if u else None,
            username=u.username if u else None,
            organization_id=organization_id if organization_id is not None
            else getattr(g, "org_id", None),
            action=action,
            detail=json.dumps(detail)[:500] if detail else None,
            ip=_client_ip(),
        ))
        db.session.commit()
    except Exception:
        db.session.rollback()
        log.exception("Audit write failed for action=%s", action)


# ---------------------------------------------------------------- tenancy/auth

def _token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _resolve_session():
    """Return (session, user, membership) for the request cookie, or (None,)*3.
    Enforces absolute expiry and idle timeout; deletes stale sessions."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None, None, None
    sess = db.session.get(Session, _token_hash(token))
    if sess is None:
        return None, None, None
    now = utcnow()
    exp = as_utc(sess.expires_at)
    if exp is not None and exp <= now:
        db.session.delete(sess)
        db.session.commit()
        return None, None, None
    last_seen = as_utc(sess.last_seen_at)
    if last_seen and (now - last_seen) > timedelta(minutes=SESSION_IDLE_MINUTES):
        db.session.delete(sess)
        db.session.commit()
        audit("session_expired_idle", user=None)
        return None, None, None
    user = db.session.get(User, sess.user_id)
    if user is None or not user.is_active:
        db.session.delete(sess)
        db.session.commit()
        return None, None, None
    membership = OrganizationMembership.query.filter_by(
        user_id=user.id, organization_id=sess.organization_id).first()
    if membership is None:
        # Active org membership was removed; fall back to any remaining one.
        membership = OrganizationMembership.query.filter_by(user_id=user.id).first()
        if membership is None:
            db.session.delete(sess)
            db.session.commit()
            return None, None, None
        sess.organization_id = membership.organization_id
        db.session.commit()
    last_seen = as_utc(sess.last_seen_at)
    if last_seen is None or (now - last_seen) > timedelta(seconds=60):
        sess.last_seen_at = now
        db.session.commit()
    return sess, user, membership


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.user is None:
            return _json_error("Authentication required", 401, "UNAUTHENTICATED")
        return view(*args, **kwargs)
    return wrapper


def has_role(*minimum_roles):
    """True when the caller's role rank is >= the lowest listed minimum role.
    Roles are hierarchical: SUPER_ADMIN > OWNER > HR_ADMIN > HR_VIEWER."""
    if g.membership is None:
        return False
    rank = ROLE_RANK.get(g.membership.role, 0)
    return any(rank >= ROLE_RANK[r] for r in minimum_roles if r in ROLE_RANK)


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(*args, **kwargs):
            if not has_role(*roles):
                log.warning("RBAC deny: user=%s role=%s path=%s",
                            g.user.username, g.membership.role, request.path)
                return _json_error("Insufficient permissions", 403, "FORBIDDEN")
            return view(*args, **kwargs)
        return wrapper
    return decorator


def org_query(model):
    """Query scoped to the caller's active organization."""
    return model.query.filter(model.organization_id == g.org_id)


def get_org_resource(model, resource_id):
    """Fetch by PK within the caller's org; returns None for missing OR
    cross-tenant IDs so callers can uniformly return 404 (no enumeration)."""
    return org_query(model).filter(model.id == resource_id).first()


def require_csrf():
    """Validate CSRF token for state-changing requests on authenticated routes."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return None
    token = request.headers.get("X-CSRF-Token", "")
    if not token or g.session is None or not hmac.compare_digest(token, g.session.csrf_token or ""):
        return _json_error("Invalid or missing CSRF token", 403, "CSRF_FAILED")
    return None
