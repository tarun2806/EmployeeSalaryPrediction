# Gunicorn production configuration for the Employee Salary Prediction API.
#
# Usage (behind a TLS-terminating reverse proxy):
#   gunicorn -c gunicorn.conf.py wsgi:app
#
# Worker/memory notes (measured locally, Phase 4/6 baselines):
#   - First model load per worker: ~3.7–4.1s (sklearn artifacts, ~tens of MB RSS).
#   - Prediction p50 after warmup: ~18ms; 5,000-row bulk job: ~8.7s.
#   - With preload_app=True the ~4s model warmup happens ONCE in the master and
#     workers inherit it via fork (copy-on-write), avoiding N× warmup cost and
#     reducing per-worker RSS growth. Keep workers modest: each sync worker can
#     hold one in-flight request; bulk jobs run in a thread pool
#     (ESPS_BULK_CONCURRENCY=4) inside a single worker.
#   - Local benchmarks do NOT predict cloud performance — size workers to the
#     target host's vCPUs/RAM after a staging measurement.

import os

bind = os.environ.get("ESPS_GUNICORN_BIND", "127.0.0.1:8000")

# Default: (2 × vCPUs) + 1 is the classic sync-worker heuristic, capped low
# because each worker holds the full ML bundle in memory.
workers = int(os.environ.get("ESPS_GUNICORN_WORKERS", "3"))
worker_class = "sync"
threads = 1

# Bulk jobs measured ~8.7s for 5k rows; allow generous headroom but stay
# below typical proxy timeouts (document Cloudflare 100s / platform limits).
timeout = int(os.environ.get("ESPS_GUNICORN_TIMEOUT", "60"))
graceful_timeout = 30
keepalive = 5

# Load sklearn artifacts once in the master; workers share pages COW.
preload_app = True

# Recycle workers periodically to bound memory growth from pandas/joblib.
max_requests = int(os.environ.get("ESPS_GUNICORN_MAX_REQUESTS", "500"))
max_requests_jitter = 50

# Access log to stdout (platform log drain picks it up); errors to stderr.
accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("ESPS_GUNICORN_LOG_LEVEL", "info")

# Do NOT daemonize; let the platform supervisor (systemd/containers) own it.
daemon = False
