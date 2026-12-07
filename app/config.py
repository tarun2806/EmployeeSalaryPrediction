"""Application configuration: paths, constants, env loading, logging.

Owns every module-level tunable and the startup configuration validation.
Environment-derived constants are defined AFTER _load_dotenv() runs so
ESPS_* values from .env are honored, matching the original import order.
"""
import json
import logging
import os
import re
from pathlib import Path

from .db_models import database_uri, is_postgres

BASE_DIR = Path(__file__).resolve().parent.parent  # repo root (app/ is a package)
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


# ------------------------------------------------------- bounded cleanup

CLEANUP_JOB_BATCH = int(os.environ.get("ESPS_CLEANUP_JOB_BATCH", "500"))
CLEANUP_SESSION_BATCH = int(os.environ.get("ESPS_CLEANUP_SESSION_BATCH", "500"))
CLEANUP_RATE_BATCH = int(os.environ.get("ESPS_CLEANUP_RATE_BATCH", "1000"))
RATE_LIMIT_RETENTION_SECONDS = int(os.environ.get("ESPS_RATE_RETENTION_SECONDS", "3600"))
AUDIT_RETENTION_DAYS = int(os.environ.get("ESPS_AUDIT_RETENTION_DAYS", "0"))  # 0 = keep
