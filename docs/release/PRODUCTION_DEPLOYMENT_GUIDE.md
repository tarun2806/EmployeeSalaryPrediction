# Production Deployment Guide

## Recommended architecture

```
visitor → Cloudflare (TLS, WAF, rate limits) → reverse proxy (nginx/Caddy)
        → gunicorn (sync workers, preload_app) → Flask app/main.py
        → PostgreSQL (managed or self-hosted, TLS)
```

**Why not Vercel serverless for this app:**

- `/api/bulk/process` measured **~8.7–11.5 s** for 5,000 rows locally — inside
  typical function limits but with little headroom once network + cold start
  are added; Vercel Hobby caps at 10 s (fluid compute can extend, but not
  guaranteed).
- Model warmup is **~2.4–7.4 s** per process; serverless instances churn, so
  warmup cost recurs and p95 latency suffers.
- Each instance holds the sklearn bundle in RAM (~235 MB RSS observed);
  serverless concurrency multiplies memory cost.
- SQLite on Vercel `/tmp` is **ephemeral** — bulk jobs, sessions, audit log
  would silently vanish. The app refuses `/tmp` SQLite in production
  (`ESPS_ENV=production` check) but a persistent volume still isn't provided.

`vercel.json` remains for a possible frontend-only or demo deployment, but
**the production target is a persistent WSGIn host + PostgreSQL.**

## Runtime

- Python **3.12** (CI-tested; 3.14 works locally).
- `pip install -r requirements.txt` (includes `gunicorn==23.0.0`).
- Serve with:

```bash
ESPS_ENV=production \
ESPS_DATABASE_URL='postgresql+psycopg://user:pass@host:5432/esps?sslmode=require' \
ESPS_SECRET_KEY='<long random>' \
ESPS_TRUSTED_PROXY=1 \
gunicorn -c gunicorn.conf.py wsgi:app
```

`gunicorn.conf.py` defaults (all env-overridable via `ESPS_GUNICORN_*`):

| Setting | Default | Rationale |
|---|---|---|
| workers | 3 | sync workers; each holds ~235 MB ML bundle — size to host RAM |
| worker_class | sync | simplest correct model; bulk uses in-process thread pool |
| threads | 1 | sync workers already concurrent across workers |
| timeout | 60 s | bulk 5k ≈ 9–12 s + headroom; below CF 100 s limit |
| graceful_timeout | 30 s | let in-flight bulk jobs finish on deploy |
| preload_app | true | one ~4 s model warmup in master; workers fork COW |
| max_requests | 500 (+50 jitter) | bound pandas/joblib memory creep |
| bind | 127.0.0.1:8000 | proxy terminates TLS; never expose directly |

Worker-count guidance: `min(2×vCPU+1, RAM_MB / ~300MB_per_worker)`. A 2 GB
host ⇒ ~3–4 workers max. Re-benchmark on the target host before raising.

## Reverse proxy (nginx sketch)

```nginx
server {
  listen 443 ssl;
  server_name app.example.com;
  ssl_certificate     /etc/letsencrypt/live/app.example.com/fullchain.pem;
  ssl_certificate_key /etc/letsencrypt/live/app.example.com/privkey.pem;
  client_max_body_size 6m;          # app limit is 5 MiB + multipart overhead

  location / {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 75s;         # > gunicorn timeout
  }
}
```

With Cloudflare in front: keep `ESPS_TRUSTED_PROXY=1` **only** when exactly one
trusted proxy hop exists (CF → nginx → gunicorn ⇒ `x_for=1` may need review;
see CLOUDFLARE_RELEASE_CHECKLIST.md).

## Process management

- **systemd** unit example: `gunicorn -c gunicorn.conf.py wsgi:app`,
  `Restart=on-failure`, `EnvironmentFile=/etc/esps/env` (mode 0600, never in
  repo or image layer).
- Docker (optional): `python:3.12-slim`, non-root user, `HEALTHCHECK` hitting
  `/api/ready`, single container per host or behind the same proxy.
- Deploy order: migrate DB first (runbook), then rolling restart so old and
  new workers share the same schema revision (migrations are additive-only).

## Health checks

- Liveness: `GET /api/health` — process + core deps.
- Readiness: `GET /api/ready` — DB reachable, migrations at head, model
  artifacts verified. Point the LB health check at `/api/ready`.
- Admin metrics: `GET /api/admin/metrics` (SUPER_ADMIN only; in-process
  counters — see MONITORING_AND_ALERTING.md).

## Startup verification checklist

1. `python scripts/verify_artifacts.py models` → OK.
2. `flask`/alembic at expected head (`alembic current` == `0003_window_end`).
3. `curl /api/ready` → 200 with model check true.
4. `curl /api/model` → payload lists active version.
5. One anonymous `/api/predict` → 200 (public path unbroken).
6. `python -m app sweep` once manually → JSON counts, no secrets printed.
