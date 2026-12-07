"""Flask application composition root: middleware, routes, app factory.

Leaf concerns live in sibling modules (Phase 1) and business services in
Phase-2 modules:
    config.py       — paths, constants, env loading, logging, startup validation
    errors.py       — _json_error
    registry.py     — model registry, manifest verification, load_all, models state
    ratelimit.py    — DB-backed fixed-window rate limiting
    security.py     — sessions, RBAC, CSRF, audit
    schema.py       — Alembic schema bootstrap + legacy migrations + admin seed
    validation.py   — request payload validation
    prediction.py   — _encode_row, _predict_row, _india_active, _shap_explanation
    bulk.py         — upload parsing, standard-model bulk pipeline, stats/summaries
    bulk_india.py   — India-model bulk pipeline
    scenario.py     — _scenario_calc (HR increment arithmetic)
    export.py       — _safe_cell, _export_headers, _export_xlsx, _export_csv
    jobs.py         — ephemeral BulkJob token store
    maintenance.py  — run_cleanup, sweeps, _METRICS/_metric_inc

Names moved to those modules are re-imported here so ``app.main.X`` and
``from app import X`` keep working — tests monkeypatch several of them.
"""
import os
import re
import secrets
import time

from flask import Flask, g, request
from flask_cors import CORS
from werkzeug.security import check_password_hash, generate_password_hash

from . import (bulk, bulk_india, config, errors, export, jobs, maintenance,
               prediction, ratelimit, registry, routes, scenario, schema,
               security, validation)
from . import salary_utils as su
from .config import (ALL_APP_FIELDS, ANALYTICS_RATE_LIMIT, API_RATE_LIMIT,
                     AUDIT_RETENTION_DAYS, BASE_DIR, BULK_CONCURRENCY,
                     BULK_JOB_TTL_MINUTES, BULK_RATE_LIMIT, BULK_REQUIRED_COLUMNS,
                     CLEANUP_JOB_BATCH, CLEANUP_RATE_BATCH, CLEANUP_SESSION_BATCH,
                     CSRF_EXEMPT_PATHS, CSRF_PROTECTED_PREFIXES, FEATURE_LABELS,
                     HISTORY_PAGE_SIZE, LEGACY_ROLE_MAP, LOGIN_LOCKOUT_SECONDS,
                     LOGIN_MAX_ATTEMPTS, MAX_BULK_COLS, MAX_BULK_ROWS,
                     MAX_CELL_CHARS, MAX_CONTENT_LENGTH, MODELS_PATH,
                     PREDICT_RATE_LIMIT, RATE_LIMIT_RETENTION_SECONDS, REGISTRY_PATH,
                     ROLES, ROLE_RANK, SESSION_COOKIE, SESSION_IDLE_MINUTES,
                     SESSION_TTL_HOURS, SIM_RATE_LIMIT, USERNAME_RE,
                     XLSX_MAX_UNCOMPRESSED, _JsonFormatter, _configure_logging,
                     _cookie_secure, _db_uri, _load_dotenv, _validate_config, log)
from .db_models import (AuditEvent, BulkJob, Organization,
                       OrganizationMembership, PredictionHistory, RateLimitHit,
                       Session, User, as_utc, db, engine_options, utcnow)
from .errors import _json_error
from .ratelimit import (_client_ip, _rate_limited, _rate_subject,
                        _rate_window_end, rate_allow, rate_peek,
                        rate_reset_prefix)
from .registry import (JOB_FAMILIES, _verify_model_manifest, active_categories,
                       active_feature_fields, active_models_dir, load_all,
                       load_registry, models)
from .schema import (BASELINE_REVISION, COLUMN_RENAMES, _alembic_config,
                     _alembic_stamp, _alembic_upgrade, _default_org,
                     _ensure_model_columns, _ensure_schema,
                     _migrate_legacy_users, _migrate_schema, _seed_admin)
from .security import (_resolve_session, _token_hash, audit, get_org_resource,
                       has_role, login_required, org_query, require_csrf,
                       role_required)
from .validation import (_as_choice, _as_float, _as_int, _err,
                         _validate_predict_payload)
from .bulk import (BULK_SEM, BULK_TEMPLATE_COLUMNS, BULK_TEMPLATE_NOTES,
                   _bulk_row_to_payload, _bulk_summary, _check_df_limits,
                   _check_xlsx_zip, _dept_stats, _process_bulk_entries,
                   _read_upload, _row_is_blank, _stats, _validate_bulk_df)
from .bulk_india import (_bulk_india_process, _bulk_india_rows,
                         _bulk_india_validate)
from .export import (_export_csv, _export_headers, _export_xlsx, _safe_cell)
from .jobs import (_get_temp_job, _new_job_token)
from .maintenance import (_LAST_JOB_SWEEP, _METRICS, _METRICS_LOCK,
                          _bounded_delete, _metric_inc, _maybe_sweep_jobs,
                          _sweep_expired_jobs, JOB_SWEEP_INTERVAL, run_cleanup)
from .prediction import (_encode_row, _india_active, _predict_row,
                         _shap_explanation)
from .routes import register_blueprints
from .scenario import _scenario_calc


def __getattr__(name):
    """Live passthrough for registry state rebound by load_all() — a plain
    ``from .registry import active_version`` would go stale after the first
    successful load."""
    if name in ("active_version", "active_meta"):
        return getattr(registry, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# ---------------------------------------------------------------- app factory

def create_app(testing=False):
    app = Flask(__name__, template_folder=str(BASE_DIR / "templates"),
                static_folder=str(BASE_DIR / "static"))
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

    register_blueprints(app)

    return app


app = create_app()
