# IP-10 — Scenario-Based Questions (debugging & design)

*Separate: **Implemented** = verified behavior. **Proposed** = improvement, not built.*

## Debugging scenarios

**Q: What happens if a model artifact is deleted?**
`SHA256SUMS` lists it → `_verify_model_manifest` finds missing file → raises → `load_all()` returns False → routes 503 `model_unavailable`. App stays up but can't predict. **Implemented.**

**Q: What happens if a checksum fails (tampered artifact)?**
Same path — manifest mismatch → fail-closed → 503. If `SHA256SUMS.sig`/`release.pub` present, Ed25519 verifies manifest first; bad signature → raise before any checksum trust. **Implemented.**

**Q: What happens if the database is unavailable?**
`create_app` → `_ensure_schema` fails → app won't boot (fail-fast at startup). `/api/ready` reports `database:false` if it degrades later. **Implemented.**

**Q: What happens if `ESPS_SECRET_KEY` is missing in prod?**
`_validate_config` raises `RuntimeError` → WSGI import fails → 500 on every route. Observed live on Vercel before env fix. **Implemented (by design).**

**Q: What happens if an XLSX upload is a zip bomb?**
`_check_xlsx_zip` sums uncompressed sizes → >64MB → rejected before pandas parses. **Implemented.**

**Q: What happens if a bulk job token expires?**
`_get_temp_job` checks `expires_at` (30min TTL) → 404/410; `run_cleanup` deletes expired rows. **Implemented.**

**Q: What happens if two users in different orgs query data?**
`org_query()` injects `organization_id == session.org` → each sees only own org; `get_org_resource` blocks cross-org record access. Verified by `profile_isolation` (11 checks). **Implemented.**

**Q: What happens on cold start with no model loaded?**
First `load_all()` lazy-loads + verifies manifest (~4s); `/api/health` reports `models_loaded:false` until then; `/api/ready` gates on `model_artifacts`. **Implemented.**

## Design scenarios

**Q: How would you support 100,000 employees in bulk?**
**Proposed:** current cap is 5,000 rows / ~8.7s per job in-process thread pool. For 100k: queue-based async workers (Celery/RQ), chunked jobs, or external batch service; raise `MAX_BULK_ROWS` only with streaming parse. Current design is intentionally bounded for serverless.

**Q: How would you prevent malicious spreadsheet uploads beyond current guards?**
**Implemented:** zip-bomb cap, size/row/col/cell limits, formula-injection escape. **Proposed:** AV scanning (ClamAV/cloud), content-type sniffing beyond extension, per-IP upload rate limit (already have bulk 20/min).

**Q: How would you improve model accuracy?**
**Proposed:** real (non-demo) datasets, more features, hyperparameter tuning, larger India coverage, drift monitoring. Current metrics are honestly reported — IBM is fictional, India is one job board.

**Q: How would you handle model drift?**
**Proposed:** log prediction distributions, compare vs training stats, alert on shift; periodic retrain + re-sign + registry bump (manual process today).

**Q: How would you introduce a new model version safely?**
**Implemented path:** retrain → artifacts → regen `SHA256SUMS` → Ed25519 sign → update `registry.json` → deploy; `ESPS_MODEL_VERSION` allows instant rollback without redeploy. All 3 versions coexist.

**Q: How would you make the demo persistent without code changes?**
Set `ESPS_DATABASE_URL` to a Postgres (Neon/Supabase) — zero code change; `_ensure_schema` migrates on boot. **Implemented capability.**

**Q: How would you reduce cold-start latency?**
**Proposed:** keep one instance warm, preload models at build, or move off serverless to gunicorn (preload_app already does this for prod path).

**Q: How would you add a new API endpoint?**
Add route to appropriate `app/routes/*.py` blueprint, use `login_required`/`role_required`/`require_csrf` decorators, `_validate_*` for input, `_json_error` for errors, `_metric_inc` for metrics — conventions already established.

**Q: How would you test a new model version?**
`ESPS_MODEL_VERSION=<new>` in tests (pattern in `test_model_versions.py`), add artifacts + manifest entries, verify `load_all` + `/api/model` + predict; artifact-integrity CI catches manifest drift.

**Q: What if you needed per-user rate limits vs per-IP?**
`_rate_subject` already supports user-scoped keys for authed routes; anonymous uses `_client_ip`.
