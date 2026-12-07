"""Database models and engine configuration (Phase 4).

Extracted from app.py so Alembic migrations can import metadata without
triggering Flask app creation. All timestamps are timezone-aware UTC
(`DateTime(timezone=True)`); SQLite stores them as naive UTC strings, which
is consistent because every write goes through `utcnow()`.
"""
import os
from datetime import datetime, timezone
from pathlib import Path

from flask_sqlalchemy import SQLAlchemy

BASE_DIR = Path(__file__).resolve().parent.parent  # repo root (app/ is a package)

db = SQLAlchemy()


def utcnow():
    """Timezone-aware UTC now. Replaces deprecated datetime.utcnow()."""
    return datetime.now(timezone.utc)


def as_utc(dt):
    """Normalize a possibly-naive datetime to aware UTC.

    SQLite returns naive datetimes even for timezone=True columns; rows
    written before the Phase 4 migration are naive UTC as well. Naive values
    are therefore interpreted as UTC — never local time."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def default_db_path():
    """Resolve the database target: ESPS_DATABASE_URL > ESPS_DB_PATH >
    Vercel /tmp fallback > repo-local history.db."""
    if os.environ.get("ESPS_DATABASE_URL"):
        return os.environ["ESPS_DATABASE_URL"]
    if os.environ.get("ESPS_DB_PATH"):
        return os.environ["ESPS_DB_PATH"]
    if os.environ.get("VERCEL"):
        # Vercel serverless provides only an ephemeral /tmp filesystem.
        return "/tmp/history.db"  # nosec B108
    return str(BASE_DIR / "history.db")


def database_uri():
    target = default_db_path()
    if target.startswith(("postgresql", "postgres", "mysql", "sqlite")):
        return target
    return f"sqlite:///{target}"


def is_postgres(uri=None):
    return (uri or database_uri()).startswith(("postgresql", "postgres"))


def engine_options(uri=None):
    """SQLAlchemy engine options per dialect.

    PostgreSQL gets an explicit bounded pool with pre-ping health checks and
    recycle; SQLite keeps SQLAlchemy's default (single-writer locking is the
    real constraint there, pooling adds nothing)."""
    uri = uri or database_uri()
    if uri.startswith(("postgresql", "postgres")):
        return {
            "pool_size": int(os.environ.get("ESPS_DB_POOL_SIZE", "5")),
            "max_overflow": int(os.environ.get("ESPS_DB_MAX_OVERFLOW", "10")),
            "pool_timeout": int(os.environ.get("ESPS_DB_POOL_TIMEOUT", "10")),
            "pool_recycle": int(os.environ.get("ESPS_DB_POOL_RECYCLE", "1800")),
            "pool_pre_ping": True,
        }
    if uri.startswith("sqlite"):
        return {"connect_args": {"timeout": 30}}
    return {}


# ---------------------------------------------------------------- models

class Organization(db.Model):
    __tablename__ = "organizations"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)


class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    last_login_at = db.Column(db.DateTime(timezone=True), nullable=True)
    memberships = db.relationship("OrganizationMembership", back_populates="user",
                                  lazy="select", cascade="all, delete-orphan")


class OrganizationMembership(db.Model):
    """Binds a user to an organization with a single role."""
    __tablename__ = "organization_memberships"
    __table_args__ = (
        db.UniqueConstraint("user_id", "organization_id", name="uq_membership_user_org"),
        db.Index("ix_membership_org", "organization_id"),
        db.Index("ix_membership_user", "user_id"),
    )
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    organization_id = db.Column(db.Integer, db.ForeignKey("organizations.id"), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="HR_VIEWER")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    user = db.relationship("User", back_populates="memberships")
    organization = db.relationship("Organization")


class Session(db.Model):
    """Server-side session. Only the SHA-256 hash of the bearer token is stored."""
    __tablename__ = "sessions"
    token_hash = db.Column(db.String(64), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    organization_id = db.Column(db.Integer, db.ForeignKey("organizations.id"), nullable=True, index=True)
    csrf_token = db.Column(db.String(64), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=False, index=True)
    last_seen_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    ip_address = db.Column(db.String(64))
    user_agent = db.Column(db.String(255))


class AuditEvent(db.Model):
    """Append-only audit trail. Never store secrets or raw employee PII."""
    __tablename__ = "audit_events"
    id = db.Column(db.Integer, primary_key=True)
    timestamp = db.Column(db.DateTime(timezone=True), default=utcnow, index=True)
    user_id = db.Column(db.Integer, nullable=True)
    username = db.Column(db.String(80))
    organization_id = db.Column(db.Integer, nullable=True, index=True)
    action = db.Column(db.String(60), nullable=False, index=True)
    detail = db.Column(db.String(500))
    ip = db.Column(db.String(64))


class PredictionHistory(db.Model):
    __tablename__ = "history"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100))
    salary = db.Column(db.Float)
    risk_score = db.Column(db.Float)
    timestamp = db.Column(db.DateTime(timezone=True), default=utcnow)
    user_id = db.Column(db.Integer, nullable=True)
    kind = db.Column(db.String(20), nullable=False, default="prediction")
    organization_id = db.Column(db.Integer, db.ForeignKey("organizations.id"),
                                nullable=True, index=True)


class RateLimitHit(db.Model):
    __tablename__ = "rate_limits"
    key = db.Column(db.String(200), primary_key=True)
    window_end = db.Column(db.Integer, nullable=False, index=True)
    count = db.Column(db.Integer, nullable=False, default=0)


class BulkJob(db.Model):
    """A bulk salary-planning run: uploaded sheet + per-employee results."""
    __tablename__ = "bulk_jobs"
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, index=True)
    model_version = db.Column(db.String(50))
    total_rows = db.Column(db.Integer, default=0)
    valid_rows = db.Column(db.Integer, default=0)
    invalid_rows = db.Column(db.Integer, default=0)
    results_json = db.Column(db.Text)
    errors_json = db.Column(db.Text)
    scenario_json = db.Column(db.Text)
    summary_json = db.Column(db.Text)
    organization_id = db.Column(db.Integer, db.ForeignKey("organizations.id"),
                                nullable=True, index=True)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # Ephemeral access token (SHA-256 hash) + expiry for anonymous bulk jobs.
    # The raw token is returned once at creation and acts as the capability.
    token_hash = db.Column(db.String(64), unique=True, nullable=True, index=True)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=True, index=True)
