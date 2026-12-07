"""WSGI entry point — preferred target for production servers.

    gunicorn -c gunicorn.conf.py wsgi:app

Equivalent to `app:app` (app.py exposes the same Flask instance at module
level); this module exists so deployments have a stable, conventional
entry point that won't change if app.py's internal structure evolves.
"""
from app import app  # noqa: F401  (re-exported WSGI application)
