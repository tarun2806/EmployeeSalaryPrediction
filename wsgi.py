"""WSGI entry point — preferred target for production servers.

    gunicorn -c gunicorn.conf.py wsgi:app

Equivalent to `app:app` (app/main.py exposes the same Flask instance); this module
exists so deployments have a stable, conventional entry point.
"""
from app import app  # noqa: F401  (re-exported WSGI application)
