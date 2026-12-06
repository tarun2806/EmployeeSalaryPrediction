import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flask.testing import FlaskClient  # noqa: E402

from app import create_app, db, RateLimitHit, PredictionHistory  # noqa: E402

ADMIN_USER = "admin"
ADMIN_PASS = "test-admin-password-123"

VALID_PAYLOAD = {
    "Name": "Test Employee", "Age": 30, "Gender": "Male",
    "Department": "Engineering", "Job_Title": "Engineer",
    "Experience": 5, "Promotion": "No", "Satisfaction": 0.7, "Hours": 160,
}


class AuthClient(FlaskClient):
    """Test client that attaches the session CSRF token to state-changing
    requests on admin-protected routes once login() populates it."""
    csrf_token = None

    def open(self, *args, **kwargs):
        method = kwargs.get("method", "GET")
        path = args[0] if args else kwargs.get("path", "")
        if (self.csrf_token and method not in ("GET", "HEAD", "OPTIONS")
                and str(path).startswith(("/api/admin", "/api/org", "/api/audit", "/api/auth"))):
            headers = dict(kwargs.get("headers") or {})
            headers.setdefault("X-CSRF-Token", self.csrf_token)
            kwargs["headers"] = headers
        return super().open(*args, **kwargs)


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("ESPS_DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("ESPS_MODEL_VERSION", "legacy")
    monkeypatch.setenv("ADMIN_USERNAME", ADMIN_USER)
    monkeypatch.setenv("ADMIN_PASSWORD", ADMIN_PASS)
    application = create_app(testing=True)
    application.test_client_class = AuthClient
    yield application


@pytest.fixture()
def client(app):
    """Anonymous public client — no authentication required."""
    return app.test_client()


@pytest.fixture()
def admin_client(app):
    """Authenticated SUPER_ADMIN client (admin APIs only)."""
    c = app.test_client()
    r = login(c)
    assert r.status_code == 200, r.get_json()
    return c


@pytest.fixture()
def anon_client(app):
    return app.test_client()


@pytest.fixture(autouse=True)
def _reset_state(app):
    with app.app_context():
        RateLimitHit.query.delete()
        db.session.commit()
    yield


def login(client, username=None, password=None):
    r = client.post("/api/auth/login", json={
        "username": username or ADMIN_USER,
        "password": password or ADMIN_PASS,
    })
    if r.status_code == 200:
        client.csrf_token = r.get_json()["csrf_token"]
    return r


def auth_headers(csrf=None):
    return {"X-CSRF-Token": csrf} if csrf else {}


def make_prediction(client, csrf=None, **overrides):
    payload = dict(VALID_PAYLOAD); payload.update(overrides)
    return client.post("/api/predict", json=payload)


def count_history(app):
    with app.app_context():
        return PredictionHistory.query.count()
