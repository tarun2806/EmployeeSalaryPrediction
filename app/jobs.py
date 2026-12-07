"""Ephemeral bulk-job token store.

Bulk jobs are bearer-token capability URLs: only the SHA-256 token hash is
persisted, jobs expire after BULK_JOB_TTL_MINUTES, and lookups return None
uniformly for unknown/expired tokens (callers respond 404).
"""
import secrets

from . import maintenance
from .db_models import BulkJob, as_utc, utcnow
from .security import _token_hash


def _new_job_token():
    """Return (raw_token, token_hash). Only the hash is persisted."""
    raw = secrets.token_urlsafe(24)
    return raw, _token_hash(raw)


def _get_temp_job(token):
    """Resolve an ephemeral bulk job by its bearer token. Returns None for
    unknown, expired, or non-ephemeral jobs — callers return 404 uniformly."""
    if not isinstance(token, str) or not 10 <= len(token) <= 100:
        return None
    maintenance._maybe_sweep_jobs()
    job = BulkJob.query.filter_by(token_hash=_token_hash(token)).first()
    exp = as_utc(job.expires_at) if job else None
    if job is None or exp is None or exp <= utcnow():
        return None
    return job
