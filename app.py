import hashlib
import hmac
import io
import json
import logging
import math
import os
import re
import secrets
import sys
import threading
import time
import zipfile
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import wraps
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import salary_utils as su
from db_models import (AuditEvent, BulkJob, Organization,
                       OrganizationMembership, PredictionHistory, RateLimitHit,
                       Session, User, as_utc, database_uri, db, engine_options,
                       is_postgres, utcnow)
from flask import Flask, g, has_request_context, jsonify, render_template, request
from flask_cors import CORS
from sqlalchemy import text
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
MODELS_PATH = BASE_DIR / "models"


def _load_dotenv():
    """Minimal .env loader (no external dependency). Real environment
    variables always take precedence. Never logs values."""
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    try:
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except OSError:
        pass


class _JsonFormatter(logging.Formatter):
    """One-line JSON logs for production aggregation. Never include request
    bodies, tokens, or PII — callers are responsible for what they log."""

    def format(self, record):
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for k in ("request_id", "method", "path", "status", "duration_ms",
                  "client_ip", "error"):
            v = getattr(record, k, None)
            if v is not None:
                payload[k] = v
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def _configure_logging():
    fmt = os.environ.get("ESPS_LOG_FORMAT", "text").strip().lower()
    handler = logging.StreamHandler()
    if fmt == "json":
        handler.setFormatter(_JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("esps")
_load_dotenv()
_configure_logging()

REGISTRY_PATH = MODELS_PATH / "registry.json"
ALL_APP_FIELDS = ["Age", "Gender", "Department", "Job_Title", "Experience",
                  "Satisfaction", "Hours", "Promotion"]
FEATURE_LABELS = ["Age", "Gender", "Dept", "Title", "Tenure", "Sat", "Hours", "Promo"]
BULK_REQUIRED_COLUMNS = [
    "Age", "Gender", "Department", "Job_Title", "Years_at_Company",
    "Satisfaction_Level", "Average_Monthly_Hours", "Promotion_Last_5Years",
]
MAX_CONTENT_LENGTH = 5 * 1024 * 1024
MAX_BULK_ROWS = 5000
MAX_BULK_COLS = 100
MAX_CELL_CHARS = 2000
XLSX_MAX_UNCOMPRESSED = 64 * 1024 * 1024  # zip-bomb guard for .xlsx uploads
API_RATE_LIMIT = 300
PREDICT_RATE_LIMIT = 60
BULK_RATE_LIMIT = 20
SIM_RATE_LIMIT = 120
ANALYTICS_RATE_LIMIT = 30
HISTORY_PAGE_SIZE = 20

# ---------------------------------------------------------------- auth config
ROLES = ("SUPER_ADMIN", "OWNER", "HR_ADMIN", "HR_VIEWER")
ROLE_RANK = {"HR_VIEWER": 1, "HR_ADMIN": 2, "OWNER": 3, "SUPER_ADMIN": 4}
LEGACY_ROLE_MAP = {"ADMIN": "SUPER_ADMIN", "HR_MANAGER": "HR_ADMIN", "ANALYST": "HR_VIEWER"}
SESSION_TTL_HOURS = float(os.environ.get("ESPS_SESSION_HOURS", "12"))
SESSION_IDLE_MINUTES = int(os.environ.get("ESPS_SESSION_IDLE_MINUTES", "120"))
LOGIN_MAX_ATTEMPTS = int(os.environ.get("ESPS_LOGIN_MAX_ATTEMPTS", "5"))
LOGIN_LOCKOUT_SECONDS = int(os.environ.get("ESPS_LOGIN_LOCKOUT_SECONDS", "300"))
SESSION_COOKIE = "esps_session"
USERNAME_RE = re.compile(r"[A-Za-z0-9_.-]{3,80}")
CSRF_EXEMPT_PATHS = {"/api/auth/login", "/api/auth/logout"}
# Admin-only surfaces: CSRF is enforced here because these routes trust the
# session cookie. Public endpoints are unauthenticated and CSRF-immune.
CSRF_PROTECTED_PREFIXES = ("/api/admin", "/api/org", "/api/audit", "/api/auth")
BULK_JOB_TTL_MINUTES = int(os.environ.get("ESPS_BULK_JOB_TTL_MINUTES", "30"))
BULK_CONCURRENCY = int(os.environ.get("ESPS_BULK_CONCURRENCY", "4"))


def _db_uri():
    return database_uri()


def _cookie_secure():
    """Secure cookie policy: ESPS_COOKIE_SECURE=1 forces Secure; =0 disables;
    unset means Secure only on HTTPS requests (auto)."""
    v = os.environ.get("ESPS_COOKIE_SECURE", "").strip().lower()
    if v in ("1", "true", "yes"):
        return True
    if v in ("0", "false", "no"):
        return False
    return None  # Flask: Secure only when request.is_secure


models = {}
active_version = "legacy"
active_meta = {}


def load_registry():
    if REGISTRY_PATH.exists():
        return json.loads(REGISTRY_PATH.read_text())
    return {"active": "legacy", "versions": {"legacy": {"dir": "models"}}}


def active_models_dir():
    reg = load_registry()
    version = os.environ.get("ESPS_MODEL_VERSION") or reg.get("active", "legacy")
    v = reg["versions"].get(version)
    if v is None:
        raise KeyError(f"Unknown model version '{version}'")
    return version, BASE_DIR / v["dir"], v


def active_feature_fields():
    feats = active_meta.get("features")
    if feats:
        return [f for f in ALL_APP_FIELDS if f in feats]
    return ALL_APP_FIELDS


def active_categories():
    return {
        "Gender": sorted(models["le_gender"].classes_.tolist()),
        "Department": sorted(models["le_dept"].classes_.tolist()),
        "Job_Title": sorted(models["le_title"].classes_.tolist()),
    }


# ---------------------------------------------------------------- helpers

# Job-title taxonomy grouping supported titles into families (UI metadata only).
JOB_FAMILIES = {
    "Research Scientist": "Research & Development",
    "Research Director": "Research & Development",
    "Laboratory Technician": "Research & Development",
    "Sales Executive": "Sales",
    "Sales Representative": "Sales",
    "Healthcare Representative": "Sales",
    "Human Resources": "Human Resources",
    "Manager": "Management",
    "Manufacturing Director": "Management",
    "Engineer": "Engineering",
    "Analyst": "Engineering",
    "Accountant": "Finance",
    "HR Specialist": "Human Resources",
}


# ---------------------------------------------------------------- helpers

def _verify_model_manifest():
    """Integrity gate for model artifacts. If models/SHA256SUMS exists, every
    listed file must match its SHA-256 before any pickle is deserialized.
    Pickle is only safe for first-party artifacts; this catches tampering or
    accidental corruption. Missing manifest = verification skipped (dev)."""
    manifest = MODELS_PATH / "SHA256SUMS"
    if not manifest.exists():
        return
    # Optional detached-signature gate: when a signed release bundle is shipped
    # (SHA256SUMS.sig + release.pub present), the manifest itself must verify
    # against the embedded public key BEFORE checksums are trusted. Absence of
    # signature files = unsigned bundle (checksum gate still enforced).
    sig, pub = MODELS_PATH / "SHA256SUMS.sig", MODELS_PATH / "release.pub"
    if sig.exists() or pub.exists():
        if not (sig.exists() and pub.exists()):
            raise ValueError("incomplete signature bundle: need both "
                             "SHA256SUMS.sig and release.pub")
        from ml.artifact_signing import verify_signature
        ok, detail = verify_signature(manifest, sig, pub)
        if not ok:
            raise ValueError(f"model manifest signature invalid: {detail}")
        log.info("Model manifest signature verified (%s)", detail)
    root = MODELS_PATH.resolve()
    checked = 0
    for line in manifest.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        digest, _, rel = line.partition("  ")
        if not rel:
            digest, _, rel = line.partition(" ")
        rel = rel.strip()
        target = (MODELS_PATH / rel).resolve()
        if target != root and root not in target.parents:
            raise ValueError(f"manifest path escapes models dir: {rel}")
        if not target.is_file():
            raise ValueError(f"manifest artifact missing: {rel}")
        actual = hashlib.sha256(target.read_bytes()).hexdigest()
        if not hmac.compare_digest(actual, digest.strip()):
            raise ValueError(f"checksum mismatch: {rel}")
        checked += 1
    log.info("Model manifest verified (%d artifacts)", checked)


def load_all():
    """Lazy-load the ACTIVE model version's artifacts. Returns True on success."""
    global active_version, active_meta
    try:
        version, mdir, vconf = active_models_dir()
    except KeyError:
        log.error("Configured model version unavailable")
        return False
    if models and models.get("_version") == version:
        return True
    models.clear()
    try:
        _verify_model_manifest()
        meta_file = vconf.get("meta_file")
        if meta_file:
            active_meta = json.loads((BASE_DIR / meta_file).read_text())
        else:
            active_meta = {"version": version, "features": ALL_APP_FIELDS}
        if vconf.get("kind") == "india_salary":
            from ml import india_infer
            india_infer._load()  # validates artifacts load
            models["_kind"] = "india_salary"
        else:
            models["_kind"] = "standard"
            for key, fname in [
                ("attr_model", "attr_model.pkl"), ("sal_model", "sal_model.pkl"),
                ("attr_scaler", "attr_scaler.pkl"), ("sal_scaler", "sal_scaler.pkl"),
                ("le_gender", "le_gender.pkl"), ("le_dept", "le_dept.pkl"),
                ("le_title", "le_title.pkl"),
            ]:
                models[key] = joblib.load(mdir / fname)
        active_version = version
        models["_version"] = version
        log.info("Loaded model version '%s' from %s", version, mdir)
        return True
    except Exception:
        log.exception("Failed to load models")
        return False


def _json_error(message, status=400, code=None, headers=None):
    payload = {"error": message}
    if code:
        payload["code"] = code
    if has_request_context():
        rid = getattr(g, "request_id", None)
        if rid:
            payload["request_id"] = rid
    resp = jsonify(payload)
    resp.status_code = status
    for k, v in (headers or {}).items():
        resp.headers[k] = v
    return resp


def _rate_limited(message, code="RATE_LIMITED", retry_after=60):
    """429 response with Retry-After + a security log line (no PII)."""
    log.warning("Rate limited: ip=%s path=%s code=%s", _client_ip(),
                request.path, code)
    return _json_error(message, 429, code, {"Retry-After": str(retry_after)})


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


def _migrate_schema(users_preexisting):
    """Add tenancy columns to pre-existing tables and backfill NULL org ids."""
    insp = db.inspect(db.engine)
    with db.engine.begin() as conn:
        hcols = {c["name"] for c in insp.get_columns("history")}
        if "organization_id" not in hcols:
            conn.exec_driver_sql(
                "ALTER TABLE history ADD COLUMN organization_id INTEGER "
                "REFERENCES organizations(id)")
        bcols = {c["name"] for c in insp.get_columns("bulk_jobs")}
        if "organization_id" not in bcols:
            conn.exec_driver_sql(
                "ALTER TABLE bulk_jobs ADD COLUMN organization_id INTEGER "
                "REFERENCES organizations(id)")
        if "created_by" not in bcols:
            conn.exec_driver_sql("ALTER TABLE bulk_jobs ADD COLUMN created_by INTEGER")
        if "token_hash" not in bcols:
            conn.exec_driver_sql("ALTER TABLE bulk_jobs ADD COLUMN token_hash VARCHAR(64)")
            conn.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS ix_bulk_jobs_token_hash ON bulk_jobs (token_hash)")
        if "expires_at" not in bcols:
            exp_type = (db.metadata.tables["bulk_jobs"].c["expires_at"].type
                        .compile(dialect=db.engine.dialect))
            conn.exec_driver_sql(
                f"ALTER TABLE bulk_jobs ADD COLUMN expires_at {exp_type}")
    # Backfill rows that predate tenancy into the default organization.
    default_org = _default_org()
    if default_org is not None:
        with db.engine.begin() as conn:
            conn.execute(text("UPDATE history SET organization_id = :o WHERE organization_id IS NULL"),
                         {"o": default_org.id})
            conn.execute(text("UPDATE bulk_jobs SET organization_id = :o WHERE organization_id IS NULL"),
                         {"o": default_org.id})
    if users_preexisting:
        _migrate_legacy_users()


def _default_org():
    name = os.environ.get("ESPS_DEFAULT_ORG_NAME", "Default Organization").strip() or "Default Organization"
    org = Organization.query.filter_by(name=name).first()
    if org is None:
        org = Organization(name=name)
        db.session.add(org)
        db.session.commit()
    return org


# Columns renamed after the initial release. The legacy ensure-path must RENAME
# (preserving data) rather than ADD an empty column when the old name exists.
COLUMN_RENAMES = {("rate_limits", "window"): "window_end"}


def _ensure_model_columns():
    """Legacy-path helper: add columns present in the models but missing from
    pre-existing tables (create_all never alters existing tables). Added
    columns are nullable; unique columns get a matching unique index.
    Backfills users.is_active so migrated accounts stay usable."""
    insp = db.inspect(db.engine)
    existing_tables = set(insp.get_table_names())
    cols_by_table = {t: {c["name"] for c in insp.get_columns(t)}
                     for t in existing_tables}
    dialect = db.engine.dialect
    added = []
    with db.engine.begin() as conn:
        for table in db.metadata.sorted_tables:
            if table.name not in existing_tables:
                continue
            have = cols_by_table[table.name]
            for col in table.columns:
                if col.name in have:
                    continue
                # Renamed column? Move the old one instead of adding an empty
                # duplicate (data preserved; old index follows the column).
                old = next((o for (t, o), n in COLUMN_RENAMES.items()
                            if t == table.name and n == col.name and o in have),
                           None)
                if old:
                    conn.exec_driver_sql(
                        f'ALTER TABLE "{table.name}" RENAME COLUMN '
                        f'"{old}" TO "{col.name}"')
                    added.append(f"{table.name}.{old}->{col.name}")
                    have.add(col.name)
                    continue
                coltype = col.type.compile(dialect=dialect)
                conn.exec_driver_sql(
                    f'ALTER TABLE "{table.name}" ADD COLUMN '
                    f'"{col.name}" {coltype}')
                added.append(f"{table.name}.{col.name}")
                if col.unique:
                    conn.exec_driver_sql(
                        f'CREATE UNIQUE INDEX IF NOT EXISTS '
                        f'"ix_{table.name}_{col.name}" '
                        f'ON "{table.name}" ("{col.name}")')
        if "users" in existing_tables and "is_active" in cols_by_table["users"]:
            # Bind a real boolean — literal 1 fails on PostgreSQL boolean cols.
            conn.execute(text(
                "UPDATE users SET is_active = :t WHERE is_active IS NULL"),
                {"t": True})
    if added:
        log.info("Added missing columns to legacy schema: %s", added)


def _migrate_legacy_users():
    """If a pre-auth `users` table with a flat `role` column exists, map each
    user into the default organization. Best-effort; new installs skip this."""
    try:
        insp = db.inspect(db.engine)
        ucols = {c["name"] for c in insp.get_columns("users")}
        if "role" not in ucols:
            return
        org = _default_org()
        for u in User.query.all():
            legacy = db.session.execute(
                text("SELECT role FROM users WHERE id = :i"), {"i": u.id}).scalar()
            if legacy is None:
                continue
            role = LEGACY_ROLE_MAP.get(str(legacy).upper(), "HR_VIEWER")
            exists = OrganizationMembership.query.filter_by(
                user_id=u.id, organization_id=org.id).first()
            if exists is None:
                db.session.add(OrganizationMembership(
                    user_id=u.id, organization_id=org.id, role=role))
        db.session.commit()
        log.info("Migrated legacy users into organization '%s'", org.name)
    except Exception:
        db.session.rollback()
        log.exception("Legacy user migration failed")


def _seed_admin():
    """Create the initial SUPER_ADMIN + organization from env vars.
    Never hardcodes credentials."""
    org = _default_org()
    if User.query.count() > 0:
        return
    username = os.environ.get("ADMIN_USERNAME", "admin").strip()
    password = os.environ.get("ADMIN_PASSWORD", "")
    if not password:
        if os.environ.get("VERCEL") or os.environ.get("ESPS_ENV", "").lower() == "production":
            # Never emit or persist a generated credential in production.
            log.error("ADMIN_PASSWORD is not set; refusing to seed a default "
                      "admin with a generated password. Set ADMIN_USERNAME and "
                      "ADMIN_PASSWORD before first deploy.")
            return
        password = secrets.token_urlsafe(12)
        log.warning(
            "DEV ONLY: no ADMIN_PASSWORD set; generated one-time admin password "
            "for '%s': %s (set ADMIN_PASSWORD env var in production)",
            username, password,
        )
    user = User(username=username, password_hash=generate_password_hash(password))
    db.session.add(user)
    db.session.flush()
    db.session.add(OrganizationMembership(
        user_id=user.id, organization_id=org.id, role="SUPER_ADMIN"))
    db.session.commit()
    log.info("Seeded initial SUPER_ADMIN '%s' in org '%s'", username, org.name)


# ---------------------------------------------------------------- validation

def _err(field, message):
    return _json_error(f"Invalid '{field}': {message}", 422, "VALIDATION_ERROR")


def _as_int(value, field, lo, hi):
    try:
        if isinstance(value, bool):
            raise ValueError
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError
        v = int(value)
    except (TypeError, ValueError):
        return None, _err(field, "must be an integer")
    if not lo <= v <= hi:
        return None, _err(field, f"must be between {lo} and {hi}")
    return v, None


def _as_float(value, field, lo, hi):
    try:
        if isinstance(value, bool):
            raise ValueError
        v = float(value)
        if not math.isfinite(v):
            raise ValueError
    except (TypeError, ValueError):
        return None, _err(field, "must be a finite number")
    if not lo <= v <= hi:
        return None, _err(field, f"must be between {lo} and {hi}")
    return v, None


def _as_choice(value, field, choices):
    if not isinstance(value, str) or value not in choices:
        return None, _err(field, f"must be one of {sorted(choices)}")
    return value, None


def _validate_predict_payload(data):
    if not isinstance(data, dict):
        return None, _json_error("Request body must be a JSON object", 400, "BAD_REQUEST")

    fields = set(active_feature_fields())
    clean = {}
    name = data.get("Name", "Anonymous")
    if not isinstance(name, str) or len(name) > 100:
        return None, _err("Name", "must be a string up to 100 chars")
    clean["Name"] = name.strip() or "Anonymous"

    age, e = _as_int(data.get("Age"), "Age", 16, 100)
    if e: return None, e
    clean["Age"] = age
    exp, e = _as_int(data.get("Experience"), "Experience", 0, 60)
    if e: return None, e
    clean["Experience"] = exp
    if "Hours" in fields:
        hours, e = _as_int(data.get("Hours"), "Hours", 0, 500)
        if e: return None, e
        clean["Hours"] = hours
    else:
        clean["Hours"] = data.get("Hours", 160)
    sat, e = _as_float(data.get("Satisfaction"), "Satisfaction", 0.0, 1.0)
    if e: return None, e
    clean["Satisfaction"] = sat
    promo, e = _as_choice(data.get("Promotion"), "Promotion", {"Yes", "No"})
    if e: return None, e
    clean["Promotion"] = promo
    cats = active_categories()
    for key in ("Gender", "Department", "Job_Title"):
        val, e = _as_choice(data.get(key), key, set(cats[key]))
        if e: return None, e
        clean[key] = val
    clean["simulate"] = bool(data.get("simulate", False))
    return clean, None


def _encode_row(clean):
    g_enc = models["le_gender"].transform([clean["Gender"]])[0]
    d_enc = models["le_dept"].transform([clean["Department"]])[0]
    t_enc = models["le_title"].transform([clean["Job_Title"]])[0]
    p = 1 if clean["Promotion"] == "Yes" else 0
    vals = {
        "Age": clean["Age"], "Gender": g_enc, "Department": d_enc,
        "Job_Title": t_enc, "Experience": clean["Experience"],
        "Satisfaction": clean["Satisfaction"], "Hours": clean.get("Hours", 0), "Promotion": p,
    }
    return np.array([vals[f] for f in active_feature_fields()], dtype=float).reshape(1, -1)


def _predict_row(X_arr):
    risk = float(models["attr_model"].predict_proba(models["attr_scaler"].transform(X_arr))[0][1])
    sal = float(models["sal_model"].predict(models["sal_scaler"].transform(X_arr))[0])
    return risk, sal


def _india_active():
    return bool(models) and models.get("_kind") == "india_salary"


def _shap_explanation(X_arr):
    try:
        import shap
        explainer = shap.TreeExplainer(models["attr_model"])
        sv = explainer.shap_values(models["attr_scaler"].transform(X_arr))
        arr = sv[1] if isinstance(sv, list) else sv
        vals = np.asarray(arr).reshape(-1)
        labels = active_feature_fields()
        order = np.argsort(-np.abs(vals))[:5]
        return [{"feature": labels[i], "impact": round(float(vals[i]), 4)} for i in order]
    except Exception:
        log.exception("SHAP explanation failed")
        return None




# ================================================================ bulk salary planning

BULK_TEMPLATE_COLUMNS = [
    "Employee_ID", "Employee_Name", "Department", "Job_Title", "Age",
    "Years_Experience", "Years_At_Company", "Current_Monthly_Salary",
    "Gender", "Satisfaction_Level", "Last_Promotion_Years", "Monthly_Hours",
    "City", "Seniority", "Industry",
]
BULK_TEMPLATE_NOTES = {
    "Employee_ID": "Unique employee identifier (required, no duplicates)",
    "Employee_Name": "Display name (optional)",
    "Department": "Must match an active model category",
    "Job_Title": "Must match an active model category",
    "Age": "16-100",
    "Years_Experience": "Total years of experience (used if Years_At_Company empty)",
    "Years_At_Company": "Tenure at company -> model Experience feature",
    "Current_Monthly_Salary": "Optional; enables increment/payroll planning",
    "Gender": "Must match an active model category",
    "Satisfaction_Level": "0.0 - 1.0",
    "Last_Promotion_Years": "Years since last promotion; <=5 maps to Promotion=Yes",
    "Monthly_Hours": "Optional; used only if the active model consumes Hours",
    "City": "Optional for India model; must match a supported city or 'Other'",
    "Seniority": "Optional; entry/mid/senior/lead/manager (auto-derived from experience)",
    "Industry": "Optional; must match a supported industry or 'Other'",
    "Current_Annual_Salary": "India model: annual INR salary (preferred over monthly)",
}


def _check_xlsx_zip(raw):
    """Reject .xlsx files whose zip entries decompress beyond the limit
    (zip-bomb / decompression-bomb guard). Returns error response or None."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            total = sum(i.file_size for i in zf.infolist())
    except zipfile.BadZipFile:
        return _json_error("File could not be parsed", 422, "MALFORMED_FILE")
    if total > XLSX_MAX_UNCOMPRESSED:
        log.warning("Rejected oversized XLSX: uncompressed=%d bytes", total)
        return _json_error("Spreadsheet expands beyond the allowed size", 413, "FILE_TOO_LARGE")
    return None


def _check_df_limits(df):
    """Post-parse structural limits: column count and per-cell string length."""
    if df.shape[1] > MAX_BULK_COLS:
        return _json_error(f"Too many columns (max {MAX_BULK_COLS})", 422, "TOO_MANY_COLUMNS")
    for col in df.columns:
        if isinstance(col, str) and len(col) > MAX_CELL_CHARS:
            return _json_error("Column name too long", 422, "CELL_TOO_LARGE")
    # String-length cap across every cell (astype(str) is vectorised).
    try:
        longest = int(df.astype(str).apply(lambda c: c.str.len().max()).max() or 0)
    except (TypeError, ValueError):
        longest = 0
    if longest > MAX_CELL_CHARS:
        return _json_error(f"Cell content exceeds {MAX_CELL_CHARS} characters", 422, "CELL_TOO_LARGE")
    return None


def _read_upload(file, allow_xlsx=True):
    """Parse uploaded CSV or XLSX into a DataFrame. Returns (df, error_response).

    Trusts neither the browser-supplied filename nor MIME type: the extension
    only selects the parser, magic bytes are verified, and structural limits
    (rows/columns/cell length/decompressed size) are enforced after parsing.
    """
    name = (file.filename or "").lower()
    raw = file.read(MAX_CONTENT_LENGTH + 1)
    if len(raw) > MAX_CONTENT_LENGTH:
        log.warning("Upload rejected: size=%d bytes", len(raw))
        return None, _json_error("File exceeds 5 MB limit", 413, "FILE_TOO_LARGE")
    is_csv = name.endswith(".csv")
    is_xlsx = allow_xlsx and name.endswith(".xlsx")
    if not (is_csv or is_xlsx):
        return None, _json_error("Only .csv and .xlsx files are accepted", 415, "UNSUPPORTED_MEDIA_TYPE")
    # Magic-byte sanity: xlsx is a ZIP (PK); csv must not look like one and must
    # not contain NUL bytes (binary masquerading as text).
    if is_xlsx and not raw.startswith(b"PK"):
        return None, _json_error("File is not a valid .xlsx workbook", 422, "MALFORMED_FILE")
    if is_csv and (raw.startswith(b"PK") or b"\x00" in raw[:8192]):
        return None, _json_error("File does not look like a CSV", 422, "MALFORMED_FILE")
    if is_xlsx:
        zerr = _check_xlsx_zip(raw)
        if zerr:
            return None, zerr
    try:
        if is_csv:
            df = pd.read_csv(io.BytesIO(raw))
        else:
            df = pd.read_excel(io.BytesIO(raw))
    except Exception:
        log.warning("Upload rejected: unparseable %s file", "csv" if is_csv else "xlsx")
        return None, _json_error("File could not be parsed", 422, "MALFORMED_FILE")
    if df is None or len(df) == 0:
        return None, _json_error("File contains no data rows", 422, "EMPTY_FILE")
    if len(df) > MAX_BULK_ROWS:
        return None, _json_error(f"Too many rows (max {MAX_BULK_ROWS})", 413, "TOO_MANY_ROWS")
    lim_err = _check_df_limits(df)
    if lim_err:
        return None, lim_err
    return df, None


def _bulk_row_to_payload(row, idx):
    """Map a spreadsheet row to the model payload. Returns (payload, missing_fields)."""
    def cell(*names):
        for n in names:
            if n in row.index and pd.notna(row[n]) and str(row[n]).strip() != "":
                return row[n]
        return None
    missing = []
    dept = cell("Department")
    title = cell("Job_Title")
    age = cell("Age")
    exp = cell("Years_At_Company", "Years_Experience", "Experience")
    sat = cell("Satisfaction_Level", "Satisfaction")
    gender = cell("Gender")
    for label, val in [("Department", dept), ("Job_Title", title), ("Age", age),
                       ("Experience", exp), ("Satisfaction", sat), ("Gender", gender)]:
        if val is None:
            missing.append(label)
    promo_years = cell("Last_Promotion_Years", "Promotion_Last_5Years")
    if promo_years is not None:
        try:
            promotion = "Yes" if float(promo_years) <= 5 else "No"
        except (TypeError, ValueError):
            promotion = "Yes" if str(promo_years).strip().lower() in ("1", "1.0", "yes", "true") else "No"
    else:
        promotion = "No"
    payload = {
        "Name": str(cell("Employee_Name") or cell("Employee_ID") or f"row-{idx}"),
        "Employee_ID": cell("Employee_ID"),
        "Employee_Name": cell("Employee_Name"),
        "Current_Monthly_Salary": cell("Current_Monthly_Salary", "Salary"),
        "Age": age, "Experience": exp, "Satisfaction": sat,
        "Gender": gender, "Department": dept, "Job_Title": title,
        "Promotion": promotion,
        "Hours": cell("Monthly_Hours", "Average_Monthly_Hours", "Hours"),
    }
    return payload, missing


def _row_is_blank(row):
    """True when every cell in the row is empty/NaN (e.g. ',,,,...' lines)."""
    for v in row:
        if pd.isna(v):
            continue
        if isinstance(v, str) and v.strip() == "":
            continue
        return False
    return True


def _validate_bulk_df(df):
    """Returns (valid_entries, errors, blank_count).

    Each entry: {row_no, payload, emp_id, emp_name, current_salary}.
    Completely empty rows are counted separately as blanks — they are neither
    valid records nor validation errors, and are reported for reconciliation:
    total_rows = valid + invalid + blank."""
    valid, errors = [], []
    blank_count = 0
    seen_ids = set()
    cats = active_categories() if models else {}
    for idx, row in df.iterrows():
        row_no = int(idx) + 2
        if _row_is_blank(row):
            blank_count += 1
            continue
        payload, missing = _bulk_row_to_payload(row, row_no)
        emp_id = payload.get("Employee_ID")
        emp_name = payload.get("Employee_Name") or payload["Name"]
        if emp_id is not None:
            emp_id = str(emp_id).strip()
            if emp_id in seen_ids:
                errors.append({"row": row_no, "EmpID": emp_id, "Employee": emp_name,
                               "error": "duplicate Employee_ID"})
                continue
            seen_ids.add(emp_id)
        if missing:
            errors.append({"row": row_no, "EmpID": emp_id, "Employee": emp_name,
                           "error": "missing required fields: " + ", ".join(missing)})
            continue
        cur = payload.get("Current_Monthly_Salary")
        cur_val = None
        if cur is not None:
            try:
                # Canonical: standard model salaries are MONTHLY (dataset
                # currency). Reject NaN/inf/negative/oversized explicitly.
                cur_val = float(su.to_decimal(cur, "Current_Monthly_Salary"))
            except su.SalaryValidationError as exc:
                errors.append({"row": row_no, "EmpID": emp_id, "Employee": emp_name,
                               "error": str(exc)})
                continue
        # Build a predict payload; _validate_predict_payload enforces categories/ranges.
        pred_payload = {k: payload[k] for k in
                        ("Name", "Age", "Experience", "Satisfaction", "Gender",
                         "Department", "Job_Title", "Promotion")}
        pred_payload["Hours"] = payload.get("Hours") if payload.get("Hours") is not None else 160
        clean, verr = _validate_predict_payload(pred_payload)
        if verr:
            errors.append({"row": row_no, "EmpID": emp_id, "Employee": emp_name,
                           "error": "validation failed"})
            continue
        valid.append({"row_no": row_no, "payload": clean, "emp_id": emp_id,
                      "emp_name": emp_name, "current_salary": cur_val,
                      "department": clean["Department"], "job_title": clean["Job_Title"]})
    return valid, errors, blank_count


def _stats(vals):
    """Mean/median/min/max over numeric values. Empty -> Nones + n=0."""
    import statistics
    clean = [float(v) for v in vals
             if v is not None and math.isfinite(float(v))]
    if not clean:
        return {"mean": None, "median": None, "min": None, "max": None, "n": 0}
    return {"mean": round(sum(clean) / len(clean), 2),
            "median": round(statistics.median(clean), 2),
            "min": round(min(clean), 2), "max": round(max(clean), 2),
            "n": len(clean)}


def _process_bulk_entries(entries):
    results = []
    unit = active_meta.get("salary_unit", "inr_monthly")
    period = su.period_of_salary_unit(unit)
    for e in entries:
        try:
            X = _encode_row(e["payload"])
            risk, sal = _predict_row(X)
            if not math.isfinite(sal) or sal < 0:
                raise ValueError("non-finite or negative model salary")
            est_d = su.to_decimal(sal, "Estimated_Salary")
            cur_d = (su.to_decimal(e["current_salary"], "Current_Salary")
                     if e["current_salary"] is not None else None)
            results.append({
                "row": e["row_no"], "EmpID": e["emp_id"], "Employee": e["emp_name"],
                "Department": e["department"], "Job_Title": e["job_title"],
                "Current_Salary": e["current_salary"],
                "Estimated_Salary": su.money_out(est_d),
                "Salary_Delta": su.money_out(est_d - cur_d) if cur_d is not None else None,
                "Salary_Unit": unit, "Salary_Period": period,
                "Risk": round(risk, 4),
                "Status": "ok", "Model": active_version,
            })
        except Exception:
            log.exception("Bulk row %s prediction failed", e["row_no"])
            results.append({"row": e["row_no"], "EmpID": e["emp_id"], "Employee": e["emp_name"],
                            "Department": e["department"], "Job_Title": e["job_title"],
                            "Current_Salary": e["current_salary"],
                            "Estimated_Salary": None, "Status": "failed",
                            "Error": "prediction failed"})
    return results


def _bulk_summary(results, errors, total, blank_rows=0):
    ok = [r for r in results if r["Status"] == "ok"]
    with_sal = [r for r in ok if r["Current_Salary"] is not None]
    est_stats = _stats([r["Estimated_Salary"] for r in ok])
    cur_stats = _stats([r["Current_Salary"] for r in with_sal])
    unit = active_meta.get("salary_unit", "inr_monthly")
    return {
        "total_rows": total, "processed": len(results), "succeeded": len(ok),
        "failed": len(results) - len(ok), "validation_errors": len(errors),
        "blank_rows": blank_rows,
        # total = succeeded + failed(prediction) + validation_errors + blank
        "reconciles": total == len(ok) + (len(results) - len(ok)) + len(errors) + blank_rows,
        "avg_estimated_salary": est_stats["mean"],
        "avg_current_salary": cur_stats["mean"],
        "median_estimated_salary": est_stats["median"],
        "min_estimated_salary": est_stats["min"],
        "max_estimated_salary": est_stats["max"],
        "employees_with_salary": len(with_sal),
        "salary_unit": unit, "salary_period": su.period_of_salary_unit(unit),
    }


def _scenario_calc(results, cfg, period="monthly"):
    """Transparent HR increment scenario — arithmetic, NOT an ML prediction.

    ``period`` is the native salary period of the job's Current_Salary values
    ("monthly" or "annual"). All money math uses Decimal; rounding happens once
    at output. Decreases are permitted down to -100% (revised >= 0). The
    function is pure: stored results are never mutated, so re-running a
    scenario never compounds."""
    if period not in ("monthly", "annual"):
        raise ValueError("period must be 'monthly' or 'annual'")
    pct = su.validate_percent(cfg.get("increment_pct", 0), "increment_pct")
    raw_dept = cfg.get("dept_increments") or {}
    if not isinstance(raw_dept, dict) or len(raw_dept) > 100:
        raise ValueError("dept_increments must be an object with at most 100 entries")
    dept_pct = {str(k)[:100]: su.validate_percent(v, "dept_increments")
                for k, v in raw_dept.items()}
    budget = cfg.get("budget")
    cap = cfg.get("cap")
    budget_d = su.to_decimal(budget, "budget") if budget is not None else None
    cap_d = su.to_decimal(cap, "cap") if cap is not None else None

    hundred = Decimal("100")
    rows = []
    cur_native = Decimal("0")      # payroll in the job's native period
    proj_native = Decimal("0")
    dept_totals = {}
    for r in results:
        if r.get("Status") != "ok" or r.get("Current_Salary") is None:
            continue
        cur = su.to_decimal(r["Current_Salary"], "Current_Salary")
        p = dept_pct.get(r.get("Department"), pct)
        revised = cur * (Decimal("1") + p / hundred)
        if revised < 0:
            revised = Decimal("0")  # defensive; pct >= -100 already prevents this
        if cap_d is not None:
            revised = min(revised, cap_d)
        diff_native = revised - cur
        cur_native += cur
        proj_native += revised
        d = dept_totals.setdefault(r.get("Department") or "Unknown",
                                   {"current": Decimal("0"), "projected": Decimal("0"),
                                    "employees": 0})
        d["current"] += cur; d["projected"] += revised; d["employees"] += 1
        # monthly/annual equivalents for consistent cross-period reporting
        cur_m = su.to_monthly(cur, period)
        rev_m = su.to_monthly(revised, period)
        rows.append({**r,
                     "Increment_Pct": float(p),
                     "Revised_Salary": su.money_out(revised),
                     "Period_Diff": su.money_out(diff_native),
                     "Monthly_Diff": su.money_out(rev_m - cur_m),
                     "Annual_Diff": su.money_out((rev_m - cur_m) * su.MONTHS_PER_YEAR)})

    # Equivalent payroll totals: legacy keys are monthly/annual equivalents so
    # labels stay truthful for BOTH periods; native keys carry the job's unit.
    cur_m_total = su.to_monthly(cur_native, period)
    proj_m_total = su.to_monthly(proj_native, period)
    cur_a_total = su.to_annual(cur_native, period)
    proj_a_total = su.to_annual(proj_native, period)
    annual_cost = proj_a_total - cur_a_total
    return {
        "rows": rows,
        "salary_period": period,
        "current_payroll": su.money_out(cur_native),
        "projected_payroll": su.money_out(proj_native),
        "payroll_period": period,
        "current_monthly_payroll": su.money_out(cur_m_total),
        "projected_monthly_payroll": su.money_out(proj_m_total),
        "current_annual_payroll": su.money_out(cur_a_total),
        "projected_annual_payroll": su.money_out(proj_a_total),
        "total_additional_annual_cost": su.money_out(annual_cost),
        "avg_increment_pct": float(pct),
        "department_impact": {k: {"current": su.money_out(v["current"]),
                                  "projected": su.money_out(v["projected"]),
                                  "employees": v["employees"],
                                  # monthly equivalents (legacy key names)
                                  "current_monthly": su.money_out(su.to_monthly(v["current"], period)),
                                  "projected_monthly": su.money_out(su.to_monthly(v["projected"], period)),
                                  # annual equivalents for period-toggle display
                                  "current_annual": su.money_out(su.to_annual(v["current"], period)),
                                  "projected_annual": su.money_out(su.to_annual(v["projected"], period))}
                              for k, v in dept_totals.items()},
        "budget": float(budget_d) if budget_d is not None else None,
        "budget_exceeded": bool(budget_d is not None and annual_cost > budget_d),
        "cap": float(cap_d) if cap_d is not None else None,
        "disclaimer": "HR-configured increment arithmetic only — not an ML prediction of deserved salary.",
    }


def _safe_cell(v):
    """Prevent spreadsheet formula injection in exported text cells."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):
        return "'" + v
    return v


def _export_headers(results):
    """Result-sheet columns; Salary_Unit/Salary_Period included when present."""
    base = ["EmpID", "Employee", "Department", "Job_Title", "Current_Salary",
            "Estimated_Salary", "Salary_Delta"]
    if any(r.get("Salary_Unit") for r in results):
        base += ["Salary_Unit", "Salary_Period"]
    if any(r.get("Salary_P10") is not None for r in results):
        base += ["Salary_P10", "Salary_P90"]
    base += ["Risk", "Status"]
    return base


def _export_xlsx(job, results, errors, scenario):
    """Build an .xlsx workbook: Results / Dept Summary / Scenario / Errors."""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Salary Results"
    headers = _export_headers(results)
    ws.append([_safe_cell(h) for h in headers])
    for r in results:
        ws.append([_safe_cell(r.get(h)) for h in headers])
    ws2 = wb.create_sheet("Department Summary")
    ws2.append(["Department", "Employees", "Avg_Estimated_Salary",
                "Median_Estimated_Salary", "Min_Estimated_Salary",
                "Max_Estimated_Salary", "Avg_Current_Salary",
                "Median_Current_Salary"])
    dept = {}
    for r in results:
        if r["Status"] != "ok":
            continue
        d = dept.setdefault(r["Department"], {"n": 0, "est": [], "cur": []})
        d["n"] += 1; d["est"].append(r["Estimated_Salary"])
        if r["Current_Salary"] is not None: d["cur"].append(r["Current_Salary"])
    import statistics
    for k, v in dept.items():
        est = [x for x in v["est"] if x is not None]
        cur = [x for x in v["cur"] if x is not None]
        ws2.append([_safe_cell(k), v["n"],
                    round(sum(est) / len(est), 2) if est else None,
                    round(statistics.median(est), 2) if est else None,
                    round(min(est), 2) if est else None,
                    round(max(est), 2) if est else None,
                    round(sum(cur) / len(cur), 2) if cur else None,
                    round(statistics.median(cur), 2) if cur else None])
    if scenario:
        ws3 = wb.create_sheet("Increment Scenario")
        period = scenario.get("salary_period") or "monthly"
        ws3.append(["Metric", "Value", "Unit/Note"])
        for k, note in (("current_payroll", f"per-{period}"),
                        ("projected_payroll", f"per-{period}"),
                        ("current_annual_payroll", "annual"),
                        ("projected_annual_payroll", "annual"),
                        ("total_additional_annual_cost", "annual"),
                        ("avg_increment_pct", "percent"),
                        ("budget_exceeded", "boolean")):
            ws3.append([k, scenario.get(k), note])
        ws3.append([])
        ws3.append(["Department", f"Current_{period.title()}", f"Projected_{period.title()}", "Employees"])
        for k, v in (scenario.get("department_impact") or {}).items():
            ws3.append([_safe_cell(k), v.get("current"), v.get("projected"), v["employees"]])
    if errors:
        ws4 = wb.create_sheet("Validation Errors")
        ws4.append(["Row", "EmpID", "Employee", "Error"])
        for e_ in errors:
            ws4.append([e_.get("row"), _safe_cell(e_.get("EmpID")), _safe_cell(e_.get("Employee")), _safe_cell(e_.get("error"))])
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def _export_csv(results, errors, scenario):
    import csv as _csv
    out = io.StringIO()
    w = _csv.writer(out)
    headers = _export_headers(results)
    w.writerow(headers)
    for r in results:
        w.writerow([_safe_cell(r.get(h)) for h in headers])
    if scenario:
        period = scenario.get("salary_period") or "monthly"
        w.writerow([])
        w.writerow(["SCENARIO", f"salary_period={period}",
                    f"salary_unit={scenario.get('salary_unit') or ''}"])
        for k in ("current_payroll", "projected_payroll", "current_annual_payroll",
                  "projected_annual_payroll", "total_additional_annual_cost",
                  "current_monthly_payroll", "projected_monthly_payroll",
                  "avg_increment_pct", "budget_exceeded"):
            w.writerow(["SCENARIO", k, scenario.get(k)])
    if errors:
        w.writerow([])
        w.writerow(["VALIDATION ERRORS"])
        w.writerow(["Row", "EmpID", "Employee", "Error"])
        for e_ in errors:
            w.writerow([e_.get("row"), e_.get("EmpID"), e_.get("Employee"), e_.get("error")])
    return out.getvalue()


def _bulk_india_rows(df):
    """Map spreadsheet rows to india-model inputs.

    Returns (entries, errors, blank_count). Salary inputs are canonicalized to
    ANNUAL INR: ``Current_Annual_Salary`` is used as-is; ``Current_Monthly_Salary``
    / ``Salary`` are explicitly treated as MONTHLY INR and converted x12 — the
    column name declares the unit, never the magnitude. Units are recorded on
    each entry so results/exports can label them."""
    from ml import india_infer
    entries, errors = [], []
    blank_count = 0
    seen = set()
    for idx, row in df.iterrows():
        row_no = int(idx) + 2
        if _row_is_blank(row):
            blank_count += 1
            continue
        def cell(*names):
            for n in names:
                if n in row.index and pd.notna(row[n]) and str(row[n]).strip() != "":
                    return row[n]
            return None
        emp_id = cell("Employee_ID")
        emp_id = str(emp_id).strip() if emp_id is not None else None
        name = cell("Employee_Name") or emp_id or f"row-{row_no}"
        if emp_id and emp_id in seen:
            errors.append({"row": row_no, "EmpID": emp_id, "Employee": name, "error": "duplicate Employee_ID"})
            continue
        if emp_id: seen.add(emp_id)
        title = cell("Job_Title", "job_title", "Title")
        if title is None:
            errors.append({"row": row_no, "EmpID": emp_id, "Employee": name, "error": "missing Job_Title"})
            continue
        canon, info, terr = india_infer.resolve_title(title)
        if terr:
            errors.append({"row": row_no, "EmpID": emp_id, "Employee": name, "error": terr})
            continue
        exp = cell("Years_Experience", "Experience", "Years_At_Company")
        exp_f = None
        if exp is not None:
            try:
                exp_f = float(exp)
                if not math.isfinite(exp_f) or not 0 <= exp_f <= 60:
                    raise ValueError
            except (TypeError, ValueError):
                errors.append({"row": row_no, "EmpID": emp_id, "Employee": name,
                               "error": "invalid experience (must be 0-60)"})
                continue
        # Salary: annual preferred; monthly column explicitly converted x12.
        cur_annual = cell("Current_Annual_Salary")
        cur_monthly = cell("Current_Monthly_Salary", "Salary")
        cur_f, cur_src = None, None
        try:
            if cur_annual is not None:
                cur_f = float(su.to_decimal(cur_annual, "Current_Annual_Salary"))
                cur_src = "inr_annual"
            elif cur_monthly is not None:
                cur_f = float(su.to_decimal(cur_monthly, "Current_Monthly_Salary")
                              * su.MONTHS_PER_YEAR)
                cur_src = "inr_monthly_x12"
        except su.SalaryValidationError as exc:
            errors.append({"row": row_no, "EmpID": emp_id, "Employee": name,
                           "error": str(exc)})
            continue
        for label, val in (("City", cell("City", "city")),
                           ("Seniority", cell("Seniority", "seniority")),
                           ("Industry", cell("Industry", "industry_category"))):
            if val is not None and (not isinstance(val, str) and not isinstance(val, (int, float))
                                    or len(str(val)) > 200):
                errors.append({"row": row_no, "EmpID": emp_id, "Employee": name,
                               "error": f"invalid {label}"})
                break
        else:
            entries.append({"row_no": row_no, "emp_id": emp_id, "emp_name": str(name),
                            "title": canon, "family": info["job_family"],
                            "department": info["department"],
                            "city": cell("City", "city"), "experience": exp_f,
                            "seniority": cell("Seniority", "seniority"),
                            "industry": cell("Industry", "industry_category"),
                            "current_salary": cur_f,
                            "current_salary_unit": cur_src or "inr_annual"})
            continue
        continue
    return entries, errors, blank_count


def _bulk_india_validate(df, filename):
    from ml import india_infer
    entries, errors, blanks = _bulk_india_rows(df)
    cats = india_infer.supported_categories()
    return jsonify({
        "filename": filename, "total_rows": int(len(df)),
        "valid_rows": len(entries), "invalid_rows": len(errors),
        "blank_rows": blanks,
        "sample_valid": [{"EmpID": e["emp_id"], "Employee": e["emp_name"],
                          "Job_Title": e["title"], "Department": e["department"]} for e in entries[:10]],
        "errors": errors[:100],
        "supported_departments": cats["Department"],
        "supported_job_titles": cats["Job_Title"],
        "supported_cities": cats["City"][:40],
        "model_version": active_version, "kind": "india_salary",
    })


def _bulk_india_process(df, filename):
    from ml import india_infer
    entries, errors, blanks = _bulk_india_rows(df)
    results = []
    for e in entries:
        try:
            r = india_infer.predict_salary(e["title"], e["experience"], e["city"],
                                           e["seniority"], e["industry"])
            if r.get("error"):
                results.append({"row": e["row_no"], "EmpID": e["emp_id"], "Employee": e["emp_name"],
                                "Department": e["department"], "Job_Title": e["title"],
                                "Current_Salary": e["current_salary"],
                                "Current_Salary_Unit": e.get("current_salary_unit"),
                                "Salary_Unit": "inr_annual", "Salary_Period": "annual",
                                "Status": "failed",
                                "Error": r["error"]})
                continue
            cur = e["current_salary"]
            est = r["salary_annual_inr"]
            if not math.isfinite(est) or est < 0:
                raise ValueError("non-finite model salary")
            est_d = su.to_decimal(est, "Estimated_Salary")
            cur_d = su.to_decimal(cur, "Current_Salary") if cur is not None else None
            results.append({
                "row": e["row_no"], "EmpID": e["emp_id"], "Employee": e["emp_name"],
                "Department": e["department"], "Job_Title": e["title"],
                "City": r.get("city_bucket"), "Current_Salary": cur,
                "Current_Salary_Unit": e.get("current_salary_unit"),
                "Estimated_Salary": su.money_out(est_d),
                "Salary_P10": r["salary_p10_inr"], "Salary_P90": r["salary_p90_inr"],
                "Salary_Delta": su.money_out(est_d - cur_d) if cur_d is not None else None,
                "Salary_Unit": "inr_annual", "Salary_Period": "annual",
                "Support_Level": r["support_level"],
                "Market_Observations": r["market_observations"],
                "Risk": None, "Status": "ok", "Model": active_version,
            })
        except Exception:
            log.exception("India bulk row %s failed", e["row_no"])
            results.append({"row": e["row_no"], "EmpID": e["emp_id"], "Employee": e["emp_name"],
                            "Department": e["department"], "Job_Title": e["title"],
                            "Current_Salary": e["current_salary"], "Status": "failed",
                            "Error": "prediction failed"})
    ok = [r for r in results if r["Status"] == "ok"]
    with_sal = [r for r in ok if r["Current_Salary"] is not None]
    est_stats = _stats([r["Estimated_Salary"] for r in ok])
    cur_stats = _stats([r["Current_Salary"] for r in with_sal])
    summary = {"total_rows": len(df), "processed": len(results), "succeeded": len(ok),
               "failed": len(results)-len(ok), "validation_errors": len(errors),
               "blank_rows": blanks,
               "reconciles": len(df) == len(ok) + (len(results)-len(ok)) + len(errors) + blanks,
               "avg_estimated_salary": est_stats["mean"],
               "median_estimated_salary": est_stats["median"],
               "min_estimated_salary": est_stats["min"],
               "max_estimated_salary": est_stats["max"],
               "avg_current_salary": cur_stats["mean"],
               "employees_with_salary": len(with_sal),
               "salary_unit": "inr_annual", "salary_period": "annual",
               "dept_stats": _dept_stats(results)}
    token, token_hash = _new_job_token()
    job = BulkJob(filename=(filename or "upload")[:255], model_version=active_version,
                  total_rows=len(df), valid_rows=len(entries), invalid_rows=len(errors),
                  results_json=json.dumps(results), errors_json=json.dumps(errors),
                  summary_json=json.dumps(summary),
                  organization_id=g.org_id, created_by=g.user.id if g.user else None,
                  token_hash=token_hash,
                  expires_at=utcnow() + timedelta(minutes=BULK_JOB_TTL_MINUTES))
    db.session.add(job); db.session.commit()
    _metric_inc("bulk_jobs_created")
    log.info("India bulk job %s (ttl %dm): %s", job.id, BULK_JOB_TTL_MINUTES, summary)
    audit("bulk_job_create", {"job_id": job.id, "total_rows": len(df)})
    return jsonify({"job_token": token, "job_id": job.id, "summary": summary,
                    "expires_in_minutes": BULK_JOB_TTL_MINUTES,
                    "sample_results": results[:10], "sample_errors": errors[:10]})


# ---------------------------------------------------------------- ephemeral bulk jobs

BULK_SEM = threading.BoundedSemaphore(BULK_CONCURRENCY)


def _rate_subject():
    """Rate-limit identity: user id when a session exists, else client IP."""
    return f"u{g.user.id}" if getattr(g, "user", None) else f"ip:{_client_ip()}"


def _new_job_token():
    """Return (raw_token, token_hash). Only the hash is persisted."""
    raw = secrets.token_urlsafe(24)
    return raw, _token_hash(raw)


# ------------------------------------------------------- bounded cleanup

CLEANUP_JOB_BATCH = int(os.environ.get("ESPS_CLEANUP_JOB_BATCH", "500"))
CLEANUP_SESSION_BATCH = int(os.environ.get("ESPS_CLEANUP_SESSION_BATCH", "500"))
CLEANUP_RATE_BATCH = int(os.environ.get("ESPS_CLEANUP_RATE_BATCH", "1000"))
RATE_LIMIT_RETENTION_SECONDS = int(os.environ.get("ESPS_RATE_RETENTION_SECONDS", "3600"))
AUDIT_RETENTION_DAYS = int(os.environ.get("ESPS_AUDIT_RETENTION_DAYS", "0"))  # 0 = keep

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
    scheduler (cron / `python app.py sweep`) or opportunistically.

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
    cleanup path is the scheduled `python app.py sweep` task — this only
    keeps abandoned jobs from accumulating between scheduled runs."""
    now = time.time()
    if now - _LAST_JOB_SWEEP[0] < JOB_SWEEP_INTERVAL:
        return
    _LAST_JOB_SWEEP[0] = now
    _sweep_expired_jobs()


def _get_temp_job(token):
    """Resolve an ephemeral bulk job by its bearer token. Returns None for
    unknown, expired, or non-ephemeral jobs — callers return 404 uniformly."""
    if not isinstance(token, str) or not 10 <= len(token) <= 100:
        return None
    _maybe_sweep_jobs()
    job = BulkJob.query.filter_by(token_hash=_token_hash(token)).first()
    exp = as_utc(job.expires_at) if job else None
    if job is None or exp is None or exp <= utcnow():
        return None
    return job


def _dept_stats(results):
    """Aggregate per-department salary stats for summaries/dashboards.
    Contains no per-employee rows."""
    dept = {}
    for r in results:
        if r.get("Status") != "ok":
            continue
        d = dept.setdefault(r.get("Department") or "Unknown",
                            {"n": 0, "est": [], "cur": []})
        d["n"] += 1
        if r.get("Estimated_Salary") is not None:
            d["est"].append(r["Estimated_Salary"])
        if r.get("Current_Salary") is not None:
            d["cur"].append(r["Current_Salary"])
    out = {}
    for k, v in dept.items():
        est, cur = _stats(v["est"]), _stats(v["cur"])
        out[k] = {"employees": v["n"],
                  "avg_estimated_salary": est["mean"],
                  "median_estimated_salary": est["median"],
                  "min_estimated_salary": est["min"],
                  "max_estimated_salary": est["max"],
                  "avg_current_salary": cur["mean"],
                  "median_current_salary": cur["median"],
                  "min_current_salary": cur["min"],
                  "max_current_salary": cur["max"]}
    return out


# ---------------------------------------------------------------- app factory

BASELINE_REVISION = "9383594ef845"


def _alembic_config():
    from alembic.config import Config
    cfg = Config(str(BASE_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BASE_DIR / "migrations"))
    return cfg


def _alembic_upgrade():
    from alembic import command
    command.upgrade(_alembic_config(), "head")


def _alembic_stamp(revision):
    from alembic import command
    command.stamp(_alembic_config(), revision)


def _ensure_schema():
    """Versioned schema management via Alembic.

    - Fresh database: `upgrade head` creates everything from migration 0001.
    - Pre-existing database without alembic_version: apply the legacy ad-hoc
      migrations (idempotent column adds for pre-tenancy schemas), create any
      missing tables, stamp the baseline revision, then upgrade — so only
      genuinely new migrations run. Never drops or recreates data.
    - Managed database: plain `upgrade head`."""
    insp = db.inspect(db.engine)
    tables = set(insp.get_table_names())
    if "alembic_version" in tables:
        db.session.rollback()  # release any incidental txn before DDL
        _alembic_upgrade()
        return
    if tables:
        users_preexisting = "users" in tables
        db.create_all()
        _ensure_model_columns()
        _migrate_schema(users_preexisting)
        # Legacy helpers can leave an open read transaction (e.g. an early
        # return in _migrate_legacy_users); on PostgreSQL that blocks the
        # ALTER TABLEs Alembic is about to run — self-deadlock. Roll back.
        db.session.rollback()
        # Stamp the BASELINE revision (not head) so migrations added after
        # the baseline still run on pre-existing databases.
        _alembic_stamp(BASELINE_REVISION)
        _alembic_upgrade()
        return
    _alembic_upgrade()


def _validate_config():
    """Startup configuration checks. Fails fast on unsafe production config;
    warns on risky-but-tolerated settings. Never logs secret values."""
    env = os.environ.get("ESPS_ENV", "").strip().lower()
    prod = env == "production" or bool(os.environ.get("VERCEL"))
    uri = database_uri()
    if prod:
        if not os.environ.get("ESPS_SECRET_KEY", "").strip():
            raise RuntimeError(
                "ESPS_SECRET_KEY must be set in production: a random per-process "
                "key breaks sessions across restarts/workers.")
        # substring check on a config URI string, not a temp path (B108: false positive)
        if uri.startswith("sqlite") and "/tmp" in uri:  # nosec B108
            log.error("PRODUCTION WARNING: database is ephemeral SQLite at %s — "
                      "all state (jobs, sessions, audit) is lost on redeploy. "
                      "Set ESPS_DATABASE_URL to PostgreSQL.", uri)
        if not is_postgres(uri):
            log.warning("PRODUCTION WARNING: non-PostgreSQL database in use "
                        "(%s scheme); verify this is intentional.",
                        uri.split(":", 1)[0])
    for var, cast in (("ESPS_SESSION_HOURS", float),
                      ("ESPS_BULK_JOB_TTL_MINUTES", int),
                      ("ESPS_BULK_CONCURRENCY", int),
                      ("ESPS_CLEANUP_JOB_BATCH", int)):
        v = os.environ.get(var)
        if v is not None:
            try:
                cast(v)
            except ValueError:
                raise RuntimeError(f"{var} must be a valid {cast.__name__}: {v!r}")


def create_app(testing=False):
    app = Flask(__name__, template_folder="templates", static_folder="static")
    _validate_config()
    secret = os.environ.get("ESPS_SECRET_KEY", "").strip()
    if not secret:
        secret = secrets.token_hex(32)
        log.warning("ESPS_SECRET_KEY not set; using a random per-process key. "
                    "Set it in production for stable sessions across restarts/workers.")
    app.secret_key = secret
    app.config.update(
        SQLALCHEMY_DATABASE_URI=_db_uri(),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS=engine_options(_db_uri()),
        MAX_CONTENT_LENGTH=MAX_CONTENT_LENGTH,
        TESTING=testing,
        SESSION_COOKIE_SECURE=_cookie_secure(),
    )
    # Only trust proxy headers when explicitly deployed behind a trusted proxy.
    if os.environ.get("ESPS_TRUSTED_PROXY", "").strip().lower() in ("1", "true", "yes"):
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
        log.info("ProxyFix enabled via ESPS_TRUSTED_PROXY")
    allowed = os.environ.get(
        "ESPS_ALLOWED_ORIGINS",
        "http://localhost:5000,http://127.0.0.1:5000",
    ).split(",")
    CORS(app, origins=[o.strip() for o in allowed if o.strip()], supports_credentials=True)
    db.init_app(app)

    @app.before_request
    def _request_id():
        """Traceability: accept a sane client X-Request-ID or generate one."""
        rid = request.headers.get("X-Request-ID", "")
        g.request_id = rid[:64] if re.fullmatch(r"[A-Za-z0-9_\-]{1,64}", rid) \
            else secrets.token_hex(8)

    @app.before_request
    def _global_rate_limit():
        if request.path.startswith("/api/"):
            _maybe_sweep_jobs()
            if not rate_allow(
                f"api:{_client_ip()}", API_RATE_LIMIT, 60
            ):
                return _rate_limited("Rate limit exceeded")

    @app.before_request
    def _load_session():
        g.session = g.user = g.membership = None
        g.org_id = None
        if not request.path.startswith("/api/"):
            return None
        if request.path in ("/api/auth/login", "/api/health"):
            return None
        sess, user, membership = _resolve_session()
        if sess is not None:
            g.session, g.user, g.membership = sess, user, membership
            g.org_id = membership.organization_id

    @app.before_request
    def _csrf_guard():
        """Central CSRF enforcement: any state-changing /api request made with
        an authenticated session must carry a matching X-CSRF-Token header.
        Unauthenticated requests are handled by the auth decorators (401/403)."""
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return None
        if not request.path.startswith("/api/") or request.path in CSRF_EXEMPT_PATHS:
            return None
        # CSRF only matters where the session cookie grants authority
        # (admin surfaces). Public endpoints authenticate nothing.
        if not request.path.startswith(CSRF_PROTECTED_PREFIXES):
            return None
        if g.session is None:
            return None
        return require_csrf()

    @app.after_request
    def _security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.is_secure:
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' https://cdn.tailwindcss.com https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.tailwindcss.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data:; connect-src 'self'"
        )
        return resp

    @app.before_request
    def _request_timer():
        g._t0 = time.perf_counter()

    @app.after_request
    def _request_id_header(resp):
        rid = getattr(g, "request_id", None)
        if rid:
            resp.headers["X-Request-ID"] = rid
        return resp

    @app.after_request
    def _access_log_and_metrics(resp):
        """Structured access log + in-process counters. Paths are sanitized:
        bulk-job capability tokens in URLs are redacted before logging."""
        t0 = getattr(g, "_t0", None)
        dur = round((time.perf_counter() - t0) * 1000, 1) if t0 else None
        path = re.sub(r"(/api/bulk/jobs/)[^/]+", r"\1<redacted>", request.path)
        _metric_inc("requests")
        if resp.status_code >= 500:
            _metric_inc("errors_5xx")
        if resp.status_code == 429:
            _metric_inc("rate_limited")
        if request.path.startswith("/api/"):
            log.info("%s %s -> %s (%sms) rid=%s ip=%s", request.method, path,
                     resp.status_code, dur, getattr(g, "request_id", None),
                     _client_ip(),
                     extra={
                         "request_id": getattr(g, "request_id", None),
                         "method": request.method, "path": path,
                         "status": resp.status_code, "duration_ms": dur,
                         "client_ip": _client_ip(),
                     })
        return resp

    with app.app_context():
        _ensure_schema()
        _seed_admin()

    # ---------------------------------------------------------- pages

    @app.route("/")
    def home():
        return render_template("index.html")

    # ---------------------------------------------------------- auth

    @app.route("/api/auth/login", methods=["POST"])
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
        cookie_secure = app.config["SESSION_COOKIE_SECURE"]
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

    @app.route("/api/auth/logout", methods=["POST"])
    def logout():
        if g.session is not None:
            db.session.delete(g.session)
            db.session.commit()
            log.info("Logout: user=%s", g.user.username if g.user else "?")
            audit("logout")
        resp = jsonify({"message": "Logged out"})
        resp.delete_cookie(SESSION_COOKIE)
        return resp

    @app.route("/api/auth/me", methods=["GET"])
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

    @app.route("/api/auth/switch-org", methods=["POST"])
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

    @app.route("/api/auth/change-password", methods=["POST"])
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

    @app.route("/api/org/members", methods=["GET"])
    @role_required("HR_ADMIN")
    def list_org_members():
        rows = (OrganizationMembership.query
                .filter_by(organization_id=g.org_id)
                .order_by(OrganizationMembership.id).all())
        return jsonify({"items": [_org_member_dict(m) for m in rows]})

    @app.route("/api/org/members", methods=["POST"])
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

    @app.route("/api/org/members/<int:member_id>", methods=["PATCH"])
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

    @app.route("/api/org/members/<int:member_id>", methods=["DELETE"])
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

    @app.route("/api/admin/users", methods=["GET"])
    @role_required("SUPER_ADMIN")
    def admin_list_users():
        users = User.query.order_by(User.id).all()
        return jsonify({"items": [{
            "id": u.id, "username": u.username, "is_active": u.is_active,
            "memberships": [{"organization_id": m.organization_id,
                             "organization_name": m.organization.name if m.organization else None,
                             "role": m.role} for m in u.memberships],
        } for u in users]})

    @app.route("/api/admin/organizations", methods=["GET"])
    @role_required("SUPER_ADMIN")
    def admin_list_orgs():
        orgs = Organization.query.order_by(Organization.id).all()
        return jsonify({"items": [{
            "id": o.id, "name": o.name,
            "created_at": o.created_at.strftime("%Y-%m-%d %H:%M:%S") if o.created_at else None,
        } for o in orgs]})

    @app.route("/api/admin/organizations", methods=["POST"])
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

    @app.route("/api/admin/users/<int:user_id>/memberships", methods=["POST"])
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

    @app.route("/api/audit", methods=["GET"])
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

    # ---------------------------------------------------------- prediction

    @app.route("/api/predict", methods=["POST"])
    def predict():
        if not rate_allow(f"predict:{_rate_subject()}", PREDICT_RATE_LIMIT, 60):
            return _rate_limited("Prediction rate limit exceeded")
        if not load_all():
            return _json_error("Prediction models unavailable", 503, "MODELS_UNAVAILABLE")
        data = request.get_json(silent=True)
        if _india_active():
            return _predict_india(data)
        clean, err = _validate_predict_payload(data)
        if err:
            return err
        try:
            X_arr = _encode_row(clean)
            risk, sal = _predict_row(X_arr)
            if not math.isfinite(sal) or not math.isfinite(risk) or sal < 0 or not 0 <= risk <= 1:
                raise ValueError("model returned non-finite/out-of-range output")
        except Exception:
            log.exception("Prediction failed")
            return _json_error("Prediction failed", 500, "PREDICTION_ERROR")

        explanation = _shap_explanation(X_arr)

        field_labels = {
            "Age": "Age", "Gender": "Gender", "Department": "Dept",
            "Job_Title": "Title", "Experience": "Tenure",
            "Satisfaction": "Sat", "Hours": "Hours", "Promotion": "Promo",
        }
        return jsonify({
            "risk": round(risk, 4),
            "salary": round(sal, 2),
            "salary_unit": active_meta.get("salary_unit", "inr_monthly"),
            "salary_period": su.period_of_salary_unit(
                active_meta.get("salary_unit", "inr_monthly")),
            "model_version": active_version,
            "feat_imp": models["attr_model"].feature_importances_.tolist(),
            "features": [field_labels[f] for f in active_feature_fields()],
            "explanation": explanation,
            "disclaimer": "Model estimate only — not a causal prediction or employment decision.",
        })

    def _predict_india(data):
        """India salary model: annual INR benchmark + quantile range."""
        if not isinstance(data, dict):
            return _json_error("Request body must be a JSON object", 400, "BAD_REQUEST")
        from ml import india_infer
        # Strict type/range validation before touching the model: the infer
        # layer does float() coercion that would otherwise 500 on bad input.
        title = data.get("Job_Title", data.get("job_title"))
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 200:
            return _err("Job_Title", "must be a string up to 200 chars")
        exp_raw = data.get("Experience", data.get("experience_years"))
        exp = None  # infer layer applies its documented default when omitted
        if exp_raw is not None:
            try:
                if isinstance(exp_raw, bool):
                    raise ValueError
                exp = float(exp_raw)
                if not math.isfinite(exp) or not 0 <= exp <= 60:
                    raise ValueError
            except (TypeError, ValueError):
                return _err("Experience", "must be a number between 0 and 60")
        for key in ("City", "city", "Seniority", "seniority", "Industry", "industry"):
            v = data.get(key)
            if v is not None and (not isinstance(v, str) or len(v) > 200):
                return _err(key, "must be a string up to 200 chars")
        res = india_infer.predict_salary(
            job_title=title,
            experience_years=exp,
            city=data.get("City", data.get("city")),
            seniority=data.get("Seniority", data.get("seniority")),
            industry=data.get("Industry", data.get("industry")),
        )
        if res.get("error"):
            return _json_error(res["error"], 422, "UNSUPPORTED_TITLE")
        try:
            est = float(res.get("salary_annual_inr"))
            if not math.isfinite(est) or est < 0:
                raise ValueError
        except (TypeError, ValueError):
            log.error("India model returned invalid salary")
            return _json_error("Prediction failed", 500, "PREDICTION_ERROR")
        name = data.get("Name", "Anonymous")
        if not isinstance(name, str) or len(name) > 100:
            return _err("Name", "must be a string up to 100 chars")
        res["model_version"] = active_version
        res["name"] = name.strip() or "Anonymous"
        return jsonify(res)

    # ---------------------------------------------------------- bulk predict

    @app.route("/api/bulk_predict", methods=["POST"])
    def bulk_predict():
        if not rate_allow(f"bulk:{_rate_subject()}", BULK_RATE_LIMIT, 60):
            return _rate_limited("Bulk analysis rate limit exceeded")
        if not load_all():
            return _json_error("Prediction models unavailable", 503, "MODELS_UNAVAILABLE")

        if "file" not in request.files:
            return _json_error("No file part", 400, "NO_FILE")
        file = request.files["file"]
        if not file or not file.filename:
            return _json_error("No selected file", 400, "NO_FILE")
        if not BULK_SEM.acquire(blocking=False):
            return _json_error("Server busy processing bulk uploads; try again shortly",
                               503, "BUSY")
        try:
            df, perr = _read_upload(file, allow_xlsx=False)
            if perr:
                return perr

            required = [c for c in BULK_REQUIRED_COLUMNS
                        if c != "Average_Monthly_Hours" or "Hours" in active_feature_fields()]
            missing = [c for c in required if c not in df.columns]
            if missing:
                return _json_error(f"Missing required columns: {', '.join(missing)}", 422, "MISSING_COLUMNS")

            results, errors = [], []
            for idx, row in df.iterrows():
                row_no = int(idx) + 2
                emp_id = row.get("Employee_ID", row_no - 1)
                try:
                    payload = {
                        "Name": str(emp_id),
                        "Age": row["Age"], "Gender": row["Gender"],
                        "Department": row["Department"], "Job_Title": row["Job_Title"],
                        "Experience": row["Years_at_Company"],
                        "Satisfaction": row["Satisfaction_Level"],
                        "Hours": row.get("Average_Monthly_Hours", 160),
                        "Promotion": "Yes" if str(row["Promotion_Last_5Years"]).strip() in ("1", "1.0", "Yes", "yes", "True") else "No",
                    }
                    clean, verr = _validate_predict_payload(payload)
                    if verr:
                        errors.append({"row": row_no, "EmpID": emp_id, "error": "validation failed"})
                        continue
                    X_arr = _encode_row(clean)
                    risk, sal = _predict_row(X_arr)
                    if not math.isfinite(sal) or sal < 0:
                        raise ValueError("non-finite model salary")
                    results.append({"EmpID": emp_id, "risk": risk,
                                    "salary": su.money_out(su.to_decimal(sal, "salary")),
                                    "dept": clean["Department"],
                                    "salary_unit": active_meta.get("salary_unit", "inr_monthly"),
                                    "salary_period": su.period_of_salary_unit(
                                        active_meta.get("salary_unit", "inr_monthly"))})
                except Exception:
                    log.exception("Bulk row %s failed", row_no)
                    errors.append({"row": row_no, "EmpID": emp_id, "error": "prediction failed"})
        finally:
            BULK_SEM.release()

        log.info("Bulk predict: %d ok, %d errors", len(results), len(errors))
        unit = active_meta.get("salary_unit", "inr_monthly")
        return jsonify({
            "results": results, "errors": errors,
            "summary": {"total": len(df), "succeeded": len(results), "failed": len(errors)},
            "salary_unit": unit, "salary_period": su.period_of_salary_unit(unit),
        })

    # ---------------------------------------------------------- model registry
    # NOTE: server-side prediction history was removed (Phase: public access).
    # Prediction history is kept in the visitor's browser (IndexedDB) only.

    @app.route("/api/model", methods=["GET"])
    def model_info():
        load_all()
        reg = load_registry()
        payload = {
            "active_version": active_version,
            "available_versions": sorted(reg.get("versions", {}).keys()),
            "features": active_feature_fields(),
            "categories": active_categories() if models and not _india_active() else {},
            "kind": "india_salary" if _india_active() else "standard",
            "salary_unit": active_meta.get("salary_unit", "inr_annual" if _india_active() else "inr_monthly"),
            "salary_period": su.period_of_salary_unit(
                active_meta.get("salary_unit", "inr_annual" if _india_active() else "inr_monthly")),
            "dataset": active_meta.get("dataset", "synthetic_demo"),
            "dataset_fingerprint": active_meta.get("dataset_fingerprint"),
            "trained_at": active_meta.get("trained_at"),
            "metrics": active_meta.get("evaluation", {}),
            "caveats": active_meta.get("caveats", []),
            "job_families": ({} if _india_active() else {t: JOB_FAMILIES.get(t, "Other") for t in active_categories().get("Job_Title", [])}),
        }
        if _india_active():
            from ml import india_infer
            payload["categories"] = india_infer.supported_categories()
            payload["job_families"] = {t: (india_infer._load()["title_info"].get(t) or {}).get("job_family", "Other")
                                       for t in payload["categories"]["Job_Title"]}
            payload["features"] = ["Job_Title", "Experience", "City", "Seniority", "Industry"]
            try:
                iv = json.loads((BASE_DIR / "ml_results" / "interval_validation.json").read_text())
                payload["interval"] = {
                    "type": "quantile_models_p10_p90_conformal",
                    "target_coverage": 0.8,
                    "holdout_coverage": iv.get("model_coverage"),
                    "holdout_mean_width_inr": iv.get("model_mean_width_inr"),
                    "conformal_adjustment_inr": iv.get("conformal_adjustment_inr"),
                    "calibration": "split_conformal_abs_nonconformity",
                    "note": "Empirical coverage on a held-out temporal split; not a guaranteed interval.",
                }
            except Exception:
                pass
            payload["caveats"] = [
                "India job-market sample (Fliar postings); annual INR benchmark.",
                "Only job titles with >=5 training observations are supported.",
                "Quantile range is not a statistical confidence interval.",
            ]
        # Column guide for bulk uploads — same source the template download uses.
        india_req = {"Job_Title"}
        std_req = {"Department", "Job_Title", "Age", "Years_At_Company",
                   "Gender", "Satisfaction_Level"}
        req = india_req if _india_active() else std_req
        payload["template_columns"] = [
            {"name": c, "required": c in req,
             "note": BULK_TEMPLATE_NOTES.get(c, "")}
            for c in BULK_TEMPLATE_COLUMNS
        ]
        payload["bulk_limits"] = {"max_file_mb": MAX_CONTENT_LENGTH // (1024 * 1024),
                                  "max_rows": MAX_BULK_ROWS,
                                  "formats": ["csv", "xlsx"]}
        return jsonify(payload)

    # ---------------------------------------------------------- analytics


    @app.route("/api/analytics/summary", methods=["GET"])
    def analytics_summary():
        # Server-side history was removed; no tenant data exists to aggregate.
        # Browser-local history lives on the client and is never sent here.
        return jsonify({
            "total": 0, "total_predictions": 0,
            "disclaimer": "No server-side prediction history is stored; "
                          "history is kept privately in your browser.",
        })

    # ---------------------------------------------------------- health


    # ---------------------------------------------------------- bulk salary planning

    @app.route("/api/bulk/template", methods=["GET"])
    def bulk_template():
        fmt = request.args.get("format", "csv")
        load_all()
        if fmt == "xlsx":
            from openpyxl import Workbook
            wb = Workbook(); ws = wb.active; ws.title = "Template"
            ws.append(BULK_TEMPLATE_COLUMNS)
            ws.append(["E001", "Example Employee", (active_categories().get("Department") or ["Engineering"])[0],
                       (active_categories().get("Job_Title") or ["Engineer"])[0], 30, 5, 3, 50000,
                       (active_categories().get("Gender") or ["Male"])[0], 0.7, 2, 160])
            ws2 = wb.create_sheet("Column Guide")
            ws2.append(["Column", "Description", "Required"])
            for c in BULK_TEMPLATE_COLUMNS:
                ws2.append([_safe_cell(c), BULK_TEMPLATE_NOTES.get(c, ""),
                            "yes" if c in ("Department", "Job_Title", "Age", "Years_At_Company", "Gender", "Satisfaction_Level") else "no"])
            bio = io.BytesIO(); wb.save(bio)
            from flask import Response
            return Response(bio.getvalue(), mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            headers={"Content-Disposition": "attachment; filename=salary_template.xlsx"})
        import csv as _csv
        out = io.StringIO(); w = _csv.writer(out)
        w.writerow(BULK_TEMPLATE_COLUMNS)
        w.writerow(["E001", "Example Employee",
                    (active_categories().get("Department") or ["Engineering"])[0],
                    (active_categories().get("Job_Title") or ["Engineer"])[0],
                    30, 5, 3, 50000,
                    (active_categories().get("Gender") or ["Male"])[0], 0.7, 2, 160])
        w.writerow([])
        w.writerow(["COLUMN GUIDE"])
        w.writerow(["Column", "Description", "Required"])
        for c in BULK_TEMPLATE_COLUMNS:
            w.writerow([c, BULK_TEMPLATE_NOTES.get(c, ""),
                        "yes" if c in ("Department", "Job_Title", "Age", "Years_At_Company", "Gender", "Satisfaction_Level") else "no"])
        from flask import Response
        return Response(out.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=salary_template.csv"})

    @app.route("/api/bulk/validate", methods=["POST"])
    def bulk_validate():
        """Parse + validate an uploaded sheet WITHOUT running predictions."""
        if not rate_allow(f"bulkval:{_rate_subject()}", 60, 60):
            return _rate_limited("Rate limit exceeded")
        if not load_all():
            return _json_error("Models unavailable", 503, "MODELS_UNAVAILABLE")
        if "file" not in request.files:
            return _json_error("No file part", 400, "NO_FILE")
        df, err = _read_upload(request.files["file"])
        if err: return err
        if _india_active():
            return _bulk_india_validate(df, request.files["file"].filename)
        valid, errors, blanks = _validate_bulk_df(df)
        cats = active_categories()
        return jsonify({
            "filename": request.files["file"].filename,
            "total_rows": int(len(df)),
            "valid_rows": len(valid), "invalid_rows": len(errors),
            "blank_rows": blanks,
            "sample_valid": [{"EmpID": e["emp_id"], "Employee": e["emp_name"],
                              "Department": e["department"], "Job_Title": e["job_title"]}
                             for e in valid[:10]],
            "errors": errors[:100],
            "supported_departments": sorted(cats["Department"]),
            "supported_job_titles": sorted(cats["Job_Title"]),
            "model_version": active_version,
        })

    @app.route("/api/bulk/process", methods=["POST"])
    def bulk_process():
        """Validate + predict + store results in an EPHEMERAL token-gated job.
        Nothing is retained beyond the TTL; there is no public job listing."""
        if not rate_allow(f"bulkproc:{_rate_subject()}", BULK_RATE_LIMIT, 60):
            return _rate_limited("Bulk processing rate limit exceeded")
        if not load_all():
            return _json_error("Models unavailable", 503, "MODELS_UNAVAILABLE")
        if "file" not in request.files:
            return _json_error("No file part", 400, "NO_FILE")
        df, err = _read_upload(request.files["file"])
        if err: return err
        # Concurrency cap: refuse fast rather than queue unbounded work.
        if not BULK_SEM.acquire(blocking=False):
            return _json_error("Server busy processing bulk uploads; try again shortly",
                               503, "BUSY")
        try:
            _sweep_expired_jobs()
            if _india_active():
                return _bulk_india_process(df, request.files["file"].filename)
            valid, errors, blanks = _validate_bulk_df(df)
            results = _process_bulk_entries(valid)
            summary = _bulk_summary(results, errors, len(df), blank_rows=blanks)
            summary["dept_stats"] = _dept_stats(results)
            token, token_hash = _new_job_token()
            job = BulkJob(
                filename=(request.files["file"].filename or "upload")[:255],
                model_version=active_version,
                total_rows=len(df), valid_rows=len(valid), invalid_rows=len(errors),
                results_json=json.dumps(results), errors_json=json.dumps(errors),
                summary_json=json.dumps(summary),
                organization_id=g.org_id, created_by=g.user.id if g.user else None,
                token_hash=token_hash,
                expires_at=utcnow() + timedelta(minutes=BULK_JOB_TTL_MINUTES),
            )
            db.session.add(job); db.session.commit()
            _metric_inc("bulk_jobs_created")
            log.info("Bulk job %s (ttl %dm): %s", job.id, BULK_JOB_TTL_MINUTES, summary)
            audit("bulk_job_create", {"job_id": job.id, "total_rows": len(df)})
            return jsonify({"job_token": token, "job_id": job.id, "summary": summary,
                            "expires_in_minutes": BULK_JOB_TTL_MINUTES,
                            "sample_results": results[:10],
                            "sample_errors": errors[:10]})
        finally:
            BULK_SEM.release()

    @app.route("/api/bulk/jobs/<string:job_token>", methods=["GET"])
    def bulk_job_detail(job_token):
        """Fetch an ephemeral job. The unguessable token IS the authorization;
        there is no listing endpoint, so jobs cannot be enumerated."""
        job = _get_temp_job(job_token)
        if job is None:
            return _json_error("Job not found or expired", 404, "NOT_FOUND")
        return jsonify({
            "id": job.id, "filename": job.filename,
            "created_at": job.created_at.strftime("%Y-%m-%d %H:%M:%S") if job.created_at else None,
            "expires_at": job.expires_at.strftime("%Y-%m-%d %H:%M:%S") if job.expires_at else None,
            "model_version": job.model_version, "total_rows": job.total_rows,
            "valid_rows": job.valid_rows, "invalid_rows": job.invalid_rows,
            "summary": json.loads(job.summary_json) if job.summary_json else None,
            "salary_unit": (json.loads(job.summary_json) or {}).get("salary_unit")
                           if job.summary_json else None,
            "salary_period": su.period_of_salary_unit(
                (json.loads(job.summary_json) or {}).get("salary_unit"))
                if job.summary_json else None,
            "results": json.loads(job.results_json) if job.results_json else [],
            "errors": json.loads(job.errors_json) if job.errors_json else [],
            "scenario": json.loads(job.scenario_json) if job.scenario_json else None,
        })

    @app.route("/api/bulk/jobs/<string:job_token>/scenario", methods=["POST"])
    def bulk_job_scenario(job_token):
        """Compute an HR increment scenario for a stored job (arithmetic only)."""
        job = _get_temp_job(job_token)
        if job is None:
            return _json_error("Job not found or expired", 404, "NOT_FOUND")
        data = request.get_json(silent=True) or {}
        results = json.loads(job.results_json) if job.results_json else []
        summary = json.loads(job.summary_json) if job.summary_json else {}
        period = su.period_of_salary_unit(summary.get("salary_unit"))
        try:
            scenario = _scenario_calc(results, data, period=period)
            scenario["salary_unit"] = summary.get("salary_unit")
        except (TypeError, ValueError) as exc:
            return _err("scenario", str(exc))
        job.scenario_json = json.dumps(scenario)
        db.session.commit()
        audit("bulk_job_scenario", {"job_id": job.id})
        return jsonify(scenario)

    @app.route("/api/bulk/jobs/<string:job_token>/export", methods=["GET"])
    def bulk_job_export(job_token):
        job = _get_temp_job(job_token)
        if job is None:
            return _json_error("Job not found or expired", 404, "NOT_FOUND")
        audit("export", {"job_id": job.id, "format": request.args.get("format", "xlsx")})
        fmt = request.args.get("format", "xlsx")
        results = json.loads(job.results_json) if job.results_json else []
        errors = json.loads(job.errors_json) if job.errors_json else []
        scenario = json.loads(job.scenario_json) if job.scenario_json else None
        from flask import Response
        if fmt == "csv":
            return Response(_export_csv(results, errors, scenario), mimetype="text/csv",
                            headers={"Content-Disposition": f"attachment; filename=salary_results_{job.id}.csv"})
        return Response(_export_xlsx(job, results, errors, scenario),
                        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f"attachment; filename=salary_results_{job.id}.xlsx"})

    @app.route("/api/bulk/jobs/<string:job_token>", methods=["DELETE"])
    def bulk_job_delete(job_token):
        """Allow the originating browser to delete its ephemeral job early."""
        job = _get_temp_job(job_token)
        if job is None:
            return _json_error("Job not found or expired", 404, "NOT_FOUND")
        db.session.delete(job)
        db.session.commit()
        audit("bulk_job_delete", {"job_id": job.id, "filename": job.filename})
        return jsonify({"message": "Job deleted"})

    @app.route("/api/health", methods=["GET"])
    def health():
        """Liveness-flavored probe: process is up and core deps respond.
        Kept minimal for compatibility — use /api/ready for dependency checks."""
        try:
            load_ok = load_all()
            db_ok = False
            try:
                db_ok = db.session.execute(db.text("SELECT 1")).scalar() == 1
            except Exception:
                log.exception("Health DB check failed")
            return jsonify({
                "status": "ok" if (load_ok and db_ok) else "degraded",
                "models_loaded": bool(models),
                "db_ok": db_ok,
            })
        except Exception:
            log.exception("Health check failed")
            return jsonify({"status": "error"}), 500

    @app.route("/api/ready", methods=["GET"])
    def ready():
        """Readiness probe: all dependencies needed to serve requests.
        Returns booleans only — no internals, paths, or error detail."""
        checks = {"database": False, "schema": False, "model_artifacts": False}
        try:
            checks["database"] = db.session.execute(
                db.text("SELECT 1")).scalar() == 1
        except Exception:
            log.exception("Readiness DB check failed")
        try:
            checks["schema"] = "alembic_version" in set(
                db.inspect(db.engine).get_table_names())
        except Exception:
            log.exception("Readiness schema check failed")
        try:
            checks["model_artifacts"] = load_all()
        except Exception:
            log.exception("Readiness model check failed")
        ok = all(checks.values())
        return jsonify({"status": "ready" if ok else "not_ready",
                        "checks": checks}), (200 if ok else 503)

    @app.route("/api/admin/metrics", methods=["GET"])
    @role_required("HR_ADMIN")
    def admin_metrics():
        """Internal operational counters — aggregates only, no PII."""
        with _METRICS_LOCK:
            snap = dict(_METRICS)
        snap["uptime_seconds"] = round(time.time() - snap.pop("started_at"), 1)
        snap["bulk_jobs_ttl_minutes"] = BULK_JOB_TTL_MINUTES
        snap["bulk_concurrency"] = BULK_CONCURRENCY
        snap["database_dialect"] = db.engine.dialect.name
        return jsonify(snap)

    return app


app = create_app()

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "sweep":
        # One-shot bounded cleanup for schedulers (cron / Task Scheduler /
        # Vercel Cron hitting a protected endpoint is NOT used — jobs are
        # ephemeral so an always-on worker is unnecessary; see docs).
        with app.app_context():
            print(json.dumps(run_cleanup(), indent=2))
    else:
        app.run(host="127.0.0.1", port=5000, debug=False)
