"""Auth & admin blueprint: sessions, org membership, super-admin, audit, metrics.

All endpoints require an authenticated session except ``/api/auth/login``
(which has its own lockout rate limit). CSRF is enforced centrally by the
app's before_request guard; role checks use the security decorators.
"""
import secrets
import time
from datetime import timedelta

from flask import Blueprint, current_app, g, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

from .. import maintenance
from ..config import (BULK_CONCURRENCY, BULK_JOB_TTL_MINUTES,
                      LOGIN_LOCKOUT_SECONDS, LOGIN_MAX_ATTEMPTS, ROLES,
                      SESSION_COOKIE, SESSION_TTL_HOURS, USERNAME_RE, log)
from ..db_models import (AuditEvent, Organization, OrganizationMembership,
                         Session, User, db, utcnow)
from ..errors import _json_error
from ..ratelimit import (_client_ip, _rate_limited, rate_allow, rate_peek,
                         rate_reset_prefix)
from ..security import (_token_hash, audit, has_role, login_required,
                        role_required)
from ..validation import _as_choice, _as_int, _err

bp = Blueprint("auth", __name__)


@bp.route("/api/auth/login", methods=["POST"])
def login():
    ip = _client_ip()
    data = request.get_json(silent=True) or {}
    username = data.get("username")
    password = data.get("password")
    if not isinstance(username, str) or not isinstance(password, str) or not username or not password:
        return _json_error("Username and password are required", 400, "BAD_REQUEST")
    username = username.strip()[:80]
    lk = f"loginfail:{ip}:{username.lower()}"
    if rate_peek(lk, LOGIN_LOCKOUT_SECONDS) >= LOGIN_MAX_ATTEMPTS:
        log.warning("Login locked out: ip=%s user=%s", ip, username)
        audit("login_locked", {"username": username})
        return _rate_limited("Too many failed attempts. Try again later.", "LOCKED_OUT", LOGIN_LOCKOUT_SECONDS)

    user = User.query.filter_by(username=username).first()
    # Constant-ish work factor: always run a hash check to reduce timing signal.
    pw_ok = check_password_hash(
        user.password_hash if user else generate_password_hash("dummy"),
        password if isinstance(password, str) else "")
    membership = None
    if user is not None and user.is_active:
        if isinstance(data.get("organization_id"), int):
            membership = OrganizationMembership.query.filter_by(
                user_id=user.id, organization_id=data["organization_id"]).first()
        if membership is None:
            membership = OrganizationMembership.query.filter_by(user_id=user.id).first()
    if user is None or not user.is_active or membership is None or not pw_ok:
        rate_allow(lk, LOGIN_MAX_ATTEMPTS, LOGIN_LOCKOUT_SECONDS)
        log.info("Failed login: ip=%s user=%s", ip, username)
        audit("login_failed", {"username": username})
        return _json_error("Invalid credentials", 401, "INVALID_CREDENTIALS")
    rate_reset_prefix(lk)

    now = utcnow()
    user.last_login_at = now
    sess = Session(
        token_hash=_token_hash(secrets.token_urlsafe(32)),
        user_id=user.id,
        organization_id=membership.organization_id,
        csrf_token=secrets.token_urlsafe(32),
        expires_at=now + timedelta(hours=SESSION_TTL_HOURS),
        last_seen_at=now,
        ip_address=ip[:64],
        user_agent=(request.user_agent.string or "")[:255],
    )
    raw_token = secrets.token_urlsafe(32)
    sess.token_hash = _token_hash(raw_token)
    db.session.add(sess)
    db.session.commit()

    resp = jsonify({
        "user": {"username": user.username},
        "role": membership.role,
        "organization": {"id": membership.organization_id,
                         "name": membership.organization.name if membership.organization else None},
        "csrf_token": sess.csrf_token,
    })
    cookie_secure = current_app.config["SESSION_COOKIE_SECURE"]
    if cookie_secure is None:
        cookie_secure = request.is_secure
    resp.set_cookie(
        SESSION_COOKIE, raw_token,
        httponly=True, samesite="Lax",
        secure=cookie_secure,
        max_age=int(SESSION_TTL_HOURS * 3600),
    )
    log.info("Login success: user=%s role=%s org=%s ip=%s",
             user.username, membership.role, membership.organization_id, ip)
    audit("login", {"role": membership.role})
    return resp


@bp.route("/api/auth/logout", methods=["POST"])
def logout():
    if g.session is not None:
        db.session.delete(g.session)
        db.session.commit()
        log.info("Logout: user=%s", g.user.username if g.user else "?")
        audit("logout")
    resp = jsonify({"message": "Logged out"})
    resp.delete_cookie(SESSION_COOKIE)
    return resp


@bp.route("/api/auth/me", methods=["GET"])
def me():
    if g.user is None:
        return _json_error("Authentication required", 401, "UNAUTHENTICATED")
    memberships = [{
        "organization_id": m.organization_id,
        "organization_name": m.organization.name if m.organization else None,
        "role": m.role,
        "active": m.organization_id == g.org_id,
    } for m in OrganizationMembership.query.filter_by(user_id=g.user.id).all()]
    return jsonify({
        "user": {"username": g.user.username, "id": g.user.id},
        "role": g.membership.role,
        "organization": {"id": g.org_id},
        "memberships": memberships,
        "csrf_token": g.session.csrf_token,
    })


@bp.route("/api/auth/switch-org", methods=["POST"])
@login_required
def switch_org():
    data = request.get_json(silent=True) or {}
    org_id, e = _as_int(data.get("organization_id"), "organization_id", 1, 2**31 - 1)
    if e:
        return e
    membership = OrganizationMembership.query.filter_by(
        user_id=g.user.id, organization_id=org_id).first()
    if membership is None:
        return _json_error("Not a member of that organization", 404, "NOT_FOUND")
    g.session.organization_id = org_id
    db.session.commit()
    audit("org_switch", {"organization_id": org_id})
    return jsonify({"organization": {"id": org_id}, "role": membership.role})


@bp.route("/api/auth/change-password", methods=["POST"])
@login_required
def change_password():
    data = request.get_json(silent=True) or {}
    current = data.get("current_password")
    new = data.get("new_password")
    if not isinstance(current, str) or not isinstance(new, str) or len(new) < 8:
        return _err("new_password", "minimum 8 characters")
    user = db.session.get(User, g.user.id)
    if not check_password_hash(user.password_hash, current):
        audit("password_change_failed")
        return _json_error("Current password is incorrect", 403, "BAD_PASSWORD")
    user.password_hash = generate_password_hash(new)
    Session.query.filter(Session.user_id == user.id,
                         Session.token_hash != g.session.token_hash).delete()
    db.session.commit()
    audit("password_change")
    log.info("Password changed by %s", user.username)
    return jsonify({"message": "Password updated; other sessions revoked"})


# ---------------------------------------------------------- org membership admin

def _org_member_dict(m):
    return {
        "id": m.id, "user_id": m.user_id,
        "username": m.user.username if m.user else None,
        "role": m.role, "is_active": m.user.is_active if m.user else False,
        "created_at": m.created_at.strftime("%Y-%m-%d %H:%M:%S") if m.created_at else None,
    }


@bp.route("/api/org/members", methods=["GET"])
@role_required("HR_ADMIN")
def list_org_members():
    rows = (OrganizationMembership.query
            .filter_by(organization_id=g.org_id)
            .order_by(OrganizationMembership.id).all())
    return jsonify({"items": [_org_member_dict(m) for m in rows]})


@bp.route("/api/org/members", methods=["POST"])
@role_required("OWNER")
def create_org_member():
    data = request.get_json(silent=True) or {}
    username = data.get("username")
    password = data.get("password")
    role = data.get("role", "HR_VIEWER")
    if not isinstance(username, str) or not USERNAME_RE.fullmatch(username):
        return _err("username", "3-80 chars, letters/digits/_.-")
    if not isinstance(password, str) or len(password) < 8:
        return _err("password", "minimum 8 characters")
    role, e = _as_choice(role, "role", set(ROLES) - {"SUPER_ADMIN"})
    if e:
        return e
    # Only SUPER_ADMIN may grant OWNER; owners may grant up to HR_ADMIN.
    if role == "OWNER" and not has_role("SUPER_ADMIN"):
        return _json_error("Only SUPER_ADMIN can grant OWNER", 403, "FORBIDDEN")
    if role == "HR_ADMIN" and has_role("HR_ADMIN") and not has_role("OWNER"):
        return _json_error("Insufficient permissions to grant HR_ADMIN", 403, "FORBIDDEN")
    user = User.query.filter_by(username=username).first()
    if user is None:
        user = User(username=username, password_hash=generate_password_hash(password))
        db.session.add(user)
        db.session.flush()
    elif not user.is_active:
        return _json_error("User account is deactivated", 409, "CONFLICT")
    existing = OrganizationMembership.query.filter_by(
        user_id=user.id, organization_id=g.org_id).first()
    if existing is not None:
        return _json_error("User is already a member of this organization", 409, "CONFLICT")
    m = OrganizationMembership(user_id=user.id, organization_id=g.org_id, role=role)
    db.session.add(m)
    db.session.commit()
    audit("member_create", {"username": username, "role": role})
    log.info("Member created: %s role=%s org=%s by %s",
             username, role, g.org_id, g.user.username)
    return jsonify(_org_member_dict(m)), 201


@bp.route("/api/org/members/<int:member_id>", methods=["PATCH"])
@role_required("OWNER")
def update_org_member(member_id):
    m = OrganizationMembership.query.filter_by(
        id=member_id, organization_id=g.org_id).first()
    if m is None:
        return _json_error("Member not found", 404, "NOT_FOUND")
    data = request.get_json(silent=True) or {}
    role = data.get("role")
    role, e = _as_choice(role, "role", set(ROLES) - {"SUPER_ADMIN"})
    if e:
        return e
    if role == "OWNER" and not has_role("SUPER_ADMIN"):
        return _json_error("Only SUPER_ADMIN can grant OWNER", 403, "FORBIDDEN")
    old = m.role
    m.role = role
    db.session.commit()
    audit("member_role_change", {"username": m.user.username if m.user else None,
                                 "from": old, "to": role})
    return jsonify(_org_member_dict(m))


@bp.route("/api/org/members/<int:member_id>", methods=["DELETE"])
@role_required("OWNER")
def remove_org_member(member_id):
    m = OrganizationMembership.query.filter_by(
        id=member_id, organization_id=g.org_id).first()
    if m is None:
        return _json_error("Member not found", 404, "NOT_FOUND")
    if m.user_id == g.user.id:
        return _json_error("Cannot remove yourself", 409, "CONFLICT")
    owners = OrganizationMembership.query.filter_by(
        organization_id=g.org_id, role="OWNER").count()
    super_admins = OrganizationMembership.query.filter_by(
        organization_id=g.org_id, role="SUPER_ADMIN").count()
    if m.role in ("OWNER", "SUPER_ADMIN") and owners + super_admins <= 1:
        return _json_error("Cannot remove the last owner/admin", 409, "CONFLICT")
    uname = m.user.username if m.user else None
    db.session.delete(m)
    db.session.commit()
    audit("member_remove", {"username": uname})
    return jsonify({"message": "Member removed"})


# ---------------------------------------------------------- super-admin

@bp.route("/api/admin/users", methods=["GET"])
@role_required("SUPER_ADMIN")
def admin_list_users():
    users = User.query.order_by(User.id).all()
    return jsonify({"items": [{
        "id": u.id, "username": u.username, "is_active": u.is_active,
        "memberships": [{"organization_id": m.organization_id,
                         "organization_name": m.organization.name if m.organization else None,
                         "role": m.role} for m in u.memberships],
    } for u in users]})


@bp.route("/api/admin/organizations", methods=["GET"])
@role_required("SUPER_ADMIN")
def admin_list_orgs():
    orgs = Organization.query.order_by(Organization.id).all()
    return jsonify({"items": [{
        "id": o.id, "name": o.name,
        "created_at": o.created_at.strftime("%Y-%m-%d %H:%M:%S") if o.created_at else None,
    } for o in orgs]})


@bp.route("/api/admin/organizations", methods=["POST"])
@role_required("SUPER_ADMIN")
def admin_create_org():
    data = request.get_json(silent=True) or {}
    name = data.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
        return _err("name", "1-120 characters")
    name = name.strip()
    if Organization.query.filter_by(name=name).first():
        return _json_error("Organization name already exists", 409, "CONFLICT")
    org = Organization(name=name)
    db.session.add(org)
    db.session.commit()
    audit("org_create", {"name": name})
    return jsonify({"id": org.id, "name": org.name}), 201


@bp.route("/api/admin/users/<int:user_id>/memberships", methods=["POST"])
@role_required("SUPER_ADMIN")
def admin_add_membership(user_id):
    user = db.session.get(User, user_id)
    if user is None:
        return _json_error("User not found", 404, "NOT_FOUND")
    data = request.get_json(silent=True) or {}
    org_id, e = _as_int(data.get("organization_id"), "organization_id", 1, 2**31 - 1)
    if e:
        return e
    if Organization.query.get(org_id) is None:
        return _json_error("Organization not found", 404, "NOT_FOUND")
    role, e = _as_choice(data.get("role", "HR_VIEWER"), "role", set(ROLES))
    if e:
        return e
    if OrganizationMembership.query.filter_by(
            user_id=user_id, organization_id=org_id).first():
        return _json_error("Membership already exists", 409, "CONFLICT")
    m = OrganizationMembership(user_id=user_id, organization_id=org_id, role=role)
    db.session.add(m)
    db.session.commit()
    audit("member_create", {"username": user.username, "role": role,
                            "organization_id": org_id, "via": "admin"})
    return jsonify({"id": m.id, "role": m.role}), 201


# ---------------------------------------------------------- audit

@bp.route("/api/audit", methods=["GET"])
@role_required("OWNER")
def get_audit():
    page, e = _as_int(request.args.get("page", 1), "page", 1, 10_000)
    if e: return e
    size, e = _as_int(request.args.get("page_size", 50), "page_size", 1, 200)
    if e: return e
    q = AuditEvent.query
    if not has_role("SUPER_ADMIN"):
        q = q.filter(AuditEvent.organization_id == g.org_id)
    elif request.args.get("organization_id"):
        oid, e2 = _as_int(request.args["organization_id"], "organization_id", 1, 2**31 - 1)
        if e2: return e2
        q = q.filter(AuditEvent.organization_id == oid)
    q = q.order_by(AuditEvent.timestamp.desc(), AuditEvent.id.desc())
    total = q.count()
    rows = q.offset((page - 1) * size).limit(size).all()
    items = [{
        "id": r.id, "timestamp": r.timestamp.strftime("%Y-%m-%d %H:%M:%S") if r.timestamp else None,
        "username": r.username, "action": r.action, "detail": r.detail,
        "organization_id": r.organization_id, "ip": r.ip,
    } for r in rows]
    return jsonify({"items": items, "page": page, "page_size": size, "total": total})


# ---------------------------------------------------------- ops metrics

@bp.route("/api/admin/metrics", methods=["GET"])
@role_required("HR_ADMIN")
def admin_metrics():
    """Internal operational counters — aggregates only, no PII."""
    with maintenance._METRICS_LOCK:
        snap = dict(maintenance._METRICS)
    snap["uptime_seconds"] = round(time.time() - snap.pop("started_at"), 1)
    snap["bulk_jobs_ttl_minutes"] = BULK_JOB_TTL_MINUTES
    snap["bulk_concurrency"] = BULK_CONCURRENCY
    snap["database_dialect"] = db.engine.dialect.name
    return jsonify(snap)
