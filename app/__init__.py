"""Employee Salary Prediction — Flask application package.

Public API is re-exported here so existing `from app import ...` usage
(tests, e2e harnesses, wsgi.py, CI checks) keeps working unchanged.

Modules:
    main.py        — composition root: middleware, routes, app factory
    config.py      — paths, constants, env loading, logging, startup validation
    errors.py      — _json_error
    registry.py    — model registry, manifest verification, load_all, models state
    ratelimit.py   — DB-backed fixed-window rate limiting
    security.py    — sessions, RBAC, CSRF, audit
    schema.py      — Alembic schema bootstrap + legacy migrations + admin seed
    validation.py  — request payload validation
    prediction.py  — single-row encode/predict/SHAP
    bulk.py        — standard-model bulk pipeline + stats/summaries
    bulk_india.py  — India-model bulk pipeline
    scenario.py    — HR increment-scenario arithmetic
    export.py      — CSV/XLSX export renderers
    jobs.py        — ephemeral bulk-job token store
    maintenance.py — bounded cleanup + request metrics
    db_models.py   — SQLAlchemy models + engine/dialect helpers
    salary_utils.py— Decimal money/period/currency utilities

Attributes are resolved lazily via __getattr__ on purpose: importing a
submodule such as `app.db_models` (e.g. from migrations/env.py) must NOT
create the Flask app, because app.main runs Alembic migrations at import
time — a nested `alembic upgrade` corrupts alembic.context's module
proxies and crashes the outer migration run. Values are deliberately NOT
cached in globals() so names rebound at runtime (e.g. registry.active_version
after load_all) always resolve fresh.
"""
import importlib

# Submodules that are safe to import eagerly: none of them imports .main.
from . import db_models, salary_utils  # noqa: F401

_SUBMODULES = frozenset({
    "bulk", "bulk_india", "config", "db_models", "errors", "export",
    "jobs", "main", "maintenance", "prediction", "ratelimit", "registry",
    "routes", "salary_utils", "scenario", "schema", "security", "validation",
})
_EXPORT_MODULES = (
    "main", "db_models", "salary_utils",
    "bulk", "bulk_india", "config", "errors", "export", "jobs",
    "maintenance", "prediction", "ratelimit", "registry", "scenario",
    "schema", "security", "validation",
)


def __getattr__(name):
    if name in _SUBMODULES:
        return importlib.import_module(f"{__name__}.{name}")
    if name.startswith("__") and name.endswith("__"):
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    for modname in _EXPORT_MODULES:
        mod = importlib.import_module(f"{__name__}.{modname}")
        try:
            value = getattr(mod, name)
        except AttributeError:
            continue
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | _SUBMODULES)
