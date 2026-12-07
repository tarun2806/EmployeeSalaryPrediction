"""Flask route blueprints.

    public.py — pages, prediction, model info, analytics, health/readiness
    auth.py   — login/logout/me/switch-org/password, org members, admin, audit
    bulk.py   — bulk template/validate/process + ephemeral job routes

Route handlers call Phase-2 services through their owning modules
(``prediction._predict_row``, ``bulk._read_upload``, …) so monkeypatching a
service module propagates to every caller — the same semantics the
single-module monolith had. Rate-limit constants are read as
``config.PREDICT_RATE_LIMIT``/``config.BULK_RATE_LIMIT`` at call time so
``app.config`` is the single patch point.
"""
from . import auth, bulk, public  # noqa: F401


def register_blueprints(app):
    app.register_blueprint(public.bp)
    app.register_blueprint(auth.bp)
    app.register_blueprint(bulk.bp)
