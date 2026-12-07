# IP-08 — Deployment & DevOps Questions (Q&A)

## Vercel/serverless

**Q: How is the app deployed on Vercel?**
`vercel.json` → `@vercel/python` builder, `wsgi.py` entry, catch-all route → Flask function. CPython 3.12, deps from `requirements.txt`.

**Q: Why did the site return 500?**
`ESPS_SECRET_KEY` wasn't set → `_validate_config` raised `RuntimeError` at `create_app()` during WSGel import. Fail-closed working as designed. Fixed by adding env var + redeploy.

**Q: Why does data disappear on Vercel?**
`VERCEL` env → `default_db_path()` returns `/tmp/history.db`; `/tmp` is ephemeral, wiped per cold start. Sessions/jobs/audit lost. `ESPS_DATABASE_URL`→Postgres is the fix (zero code change).

**Q: What is cold-start cost?**
`create_app()` + lazy `load_all()` → ~4s sklearn/pandas model warmup per instance; `joblib` warns serial mode (no `/dev/shm`). Every idle instance pays it once.

**Q: What env vars does Vercel need?**
Minimum: `ESPS_SECRET_KEY` (required). Recommended: `ESPS_MODEL_VERSION=india-salary` (currently set), `ESPS_DATABASE_URL` (Postgres for persistence), `ESPS_ALLOWED_ORIGINS`. Full 29-var reference in doc 13.

**Q: How do you force a Vercel redeploy?**
Push any commit to `main` (Vercel rebuilds), or dashboard → Deployments → Redeploy. Env vars apply only to new deployments.

## Gunicorn/production

**Q: How is the production deployment configured?**
`gunicorn -c gunicorn.conf.py wsgi:app` — `preload_app=True` (model warmup once in master, workers fork COW), `workers=3`, `timeout=60`, `max_requests=500` recycle, `ESPS_GUNICORN_*` overrides.

**Q: Why `preload_app=True`?**
Loads ~4s sklearn artifacts once in master; forked workers share pages copy-on-write — avoids N× warmup and reduces per-worker RSS.

**Q: What DB for production?**
PostgreSQL via `ESPS_DATABASE_URL=postgresql+psycopg://...` — `psycopg[binary]` driver, `pool_pre_ping`, `timestamptz` (migration `0002`).

## CI/CD

**Q: What CI runs on every push?**
3 workflows: `ci.yml` (backend-tests, pytest, artifact-integrity, postgres-tests, dep-audit), `e2e.yml` (playwright, isolation), `security.yml` (bandit, pip-audit, secret-scan, artifact-integrity). 8 required checks.

**Q: What does each security job do?**
`sast` = bandit `-ll` on `app/ ml/ scripts/`; `dependency-audit` = pip-audit; `secret-scan` = gitleaks/trufflehog-style; `model-artifact-integrity` = `verify_artifacts.py` (24 signed artifacts).

**Q: How are migrations run in deploy?**
`_ensure_schema` in `create_app` → `alembic upgrade head` (or legacy migrate path) on boot — automatic, no manual step.

**Q: How are model artifacts deployed?**
Bundled in repo → Vercel function filesystem (read-only but present); gunicorn reads from repo disk. `verify_artifacts.py` validates before trust.

## Config management

**Q: How are the 29 `ESPS_*` vars managed?**
`.env.example` documents all; `_validate_config` validates prod requirements; `ENVIRONMENT_VARIABLE_MATRIX.md` is the canonical reference.

**Q: How do you rotate `ESPS_SECRET_KEY`?**
Generate new (`openssl rand -hex 32`), update env, redeploy — invalidates all sessions (users re-login). Documented in security docs.

**Q: How do you roll back a model?**
Set `ESPS_MODEL_VERSION=legacy` (or previous version) → redeploy; registry supports all 3 versions simultaneously.
