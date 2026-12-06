"""Admin-surface security tests. Public features require NO auth; these cover
only the separately-protected administrative endpoints (/api/admin, /api/org,
/api/audit, /api/auth/*)."""
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

from app import (AuditEvent, Organization, OrganizationMembership, Session,
                 User, db)
from conftest import ADMIN_PASS, ADMIN_USER, login

PW = "pw-" + "x" * 10


def _mk_user(app, username, password=PW, org_id=1, role="HR_VIEWER"):
    with app.app_context():
        u = User(username=username, password_hash=generate_password_hash(password))
        db.session.add(u); db.session.flush()
        db.session.add(OrganizationMembership(user_id=u.id, organization_id=org_id, role=role))
        db.session.commit()
        return u.id


def _client_as(app, username, password=PW):
    c = app.test_client()
    r = c.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.get_json()
    c.csrf_token = r.get_json()["csrf_token"]
    return c


# ---------------------------------------------------------------- public stays public

def test_public_endpoints_need_no_auth(client):
    assert client.get("/").status_code == 200
    assert client.get("/api/model").status_code == 200
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/analytics/summary").status_code == 200
    assert client.get("/api/bulk/template?format=csv").status_code == 200


# ---------------------------------------------------------------- admin auth

def test_admin_endpoints_reject_anonymous(anon_client):
    assert anon_client.get("/api/admin/users").status_code == 401
    assert anon_client.get("/api/admin/organizations").status_code == 401
    assert anon_client.get("/api/org/members").status_code == 401
    assert anon_client.get("/api/audit").status_code == 401
    assert anon_client.get("/api/auth/me").status_code == 401


def test_non_admin_forbidden_from_admin_apis(app):
    _mk_user(app, "viewer1", role="HR_VIEWER")
    c = _client_as(app, "viewer1")
    assert c.get("/api/admin/users").status_code == 403
    assert c.get("/api/org/members").status_code == 403
    assert c.get("/api/audit").status_code == 403
    # but public features still work for them
    assert c.get("/api/model").status_code == 200


def test_super_admin_access(admin_client):
    assert admin_client.get("/api/admin/users").status_code == 200
    assert admin_client.get("/api/admin/organizations").status_code == 200
    assert admin_client.get("/api/audit").status_code == 200
    users = admin_client.get("/api/admin/users").get_json()["items"]
    assert any(u["username"] == ADMIN_USER for u in users)


def test_login_logout_session(app):
    c = app.test_client()
    r = c.post("/api/auth/login", json={"username": ADMIN_USER, "password": ADMIN_PASS})
    assert r.status_code == 200
    assert "esps_session=" in r.headers.get("Set-Cookie", "")
    assert c.get("/api/auth/me").status_code == 200
    assert c.post("/api/auth/logout").status_code == 200
    assert c.get("/api/auth/me").status_code == 401


def test_login_failures_generic_and_lockout(app):
    c = app.test_client()
    r = c.post("/api/auth/login", json={"username": "ghost", "password": "whatever-1"})
    assert r.status_code == 401 and r.get_json()["error"] == "Invalid credentials"
    for _ in range(5):
        c.post("/api/auth/login", json={"username": ADMIN_USER, "password": "bad-pass-99"})
    assert c.post("/api/auth/login",
                  json={"username": ADMIN_USER, "password": ADMIN_PASS}).status_code == 429


def test_session_expiry_and_idle(app):
    c = app.test_client(); login(c)
    with app.app_context():
        s = Session.query.first()
        s.expires_at = datetime.utcnow() - timedelta(seconds=1)
        db.session.commit()
    assert c.get("/api/auth/me").status_code == 401

    c2 = app.test_client(); login(c2)
    with app.app_context():
        s = Session.query.order_by(Session.created_at.desc()).first()
        s.last_seen_at = datetime.utcnow() - timedelta(minutes=121)
        db.session.commit()
    assert c2.get("/api/auth/me").status_code == 401


def test_session_token_stored_hashed(app):
    c = app.test_client(); login(c)
    cookie = c.get_cookie("esps_session").value
    import hashlib
    with app.app_context():
        assert Session.query.filter_by(token_hash=cookie).first() is None
        assert Session.query.filter_by(
            token_hash=hashlib.sha256(cookie.encode()).hexdigest()).first() is not None


def test_password_change_revokes_other_sessions(app):
    c1 = app.test_client(); login(c1)
    c2 = app.test_client(); login(c2)
    r = c1.post("/api/auth/change-password", json={
        "current_password": ADMIN_PASS, "new_password": "brand-new-pass-9"})
    assert r.status_code == 200
    assert c2.get("/api/auth/me").status_code == 401


def test_csrf_on_admin_routes(app):
    c = app.test_client(); login(c)
    c.csrf_token = None  # simulate missing header
    r = c.post("/api/admin/organizations", json={"name": "NoCsrf Org"})
    assert r.status_code == 403 and r.get_json()["code"] == "CSRF_FAILED"
    # public mutating endpoints do NOT require CSRF (no ambient auth)
    r2 = c.post("/api/predict", json={
        "Name": "T", "Age": 30, "Gender": "Male", "Department": "Engineering",
        "Job_Title": "Engineer", "Experience": 5, "Promotion": "No",
        "Satisfaction": 0.7, "Hours": 160})
    assert r2.status_code == 200


def test_member_management_owner(app):
    _mk_user(app, "owner1", role="OWNER")
    owner = _client_as(app, "owner1")
    r = owner.post("/api/org/members", json={
        "username": "hire1", "password": "password123", "role": "HR_VIEWER"})
    assert r.status_code == 201
    mid = r.get_json()["id"]
    assert owner.patch(f"/api/org/members/{mid}", json={"role": "HR_ADMIN"}).status_code == 200
    assert owner.delete(f"/api/org/members/{mid}").status_code == 200
    assert owner.post("/api/org/members", json={
        "username": "boss2", "password": "password123", "role": "OWNER"}).status_code == 403


def test_audit_trail(app, admin_client):
    admin_client.post("/api/auth/logout")
    login(admin_client)
    admin_client.post("/api/admin/organizations", json={"name": "Audited Org"})
    with app.app_context():
        actions = {a.action for a in AuditEvent.query.all()}
    assert {"login", "logout", "org_create"} <= actions
