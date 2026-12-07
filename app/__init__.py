"""Employee Salary Prediction — Flask application package.

Public API is re-exported here so existing `from app import ...` usage
(tests, e2e harnesses, wsgi.py, CI checks) keeps working unchanged.

Modules:
    main.py        — Flask app factory, routes, bulk pipeline, admin APIs
    db_models.py   — SQLAlchemy models + engine/dialect helpers
    salary_utils.py— Decimal money/period/currency utilities

Attributes are resolved lazily via __getattr__ on purpose: importing a
submodule such as `app.db_models` (e.g. from migrations/env.py) must NOT
create the Flask app, because app.main runs Alembic migrations at import
time — a nested `alembic upgrade` corrupts alembic.context's module
proxies and crashes the outer migration run.
"""
import importlib

# Submodules that are safe to import eagerly: neither imports .main.
from . import db_models, salary_utils  # noqa: F401

_SUBMODULES = frozenset({"db_models", "salary_utils", "main"})
_EXPORT_MODULES = ("main", "db_models", "salary_utils")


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
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | _SUBMODULES)
