# 15 — Limitations & Future Improvements

*Strict separation: **Implemented** = verified in source. **Proposed** = not built.*

## Current limitations (verified)

### Product/model
- **Demo-grade datasets.** IBM HR Analytics is fictional sample data; India model trained on ~13k postings from one job board. Predictions are benchmarks, not offers — the API itself returns a `disclaimer` saying so.
- **Legacy salary model has ~zero holdout skill** — documented honestly in `legacy_meta.json`/`phase3_legacy_eval.json`; kept for compatibility only.
- **Attrition F1 is low** (~0.29–0.37 balanced) due to class imbalance — usable for triage, not decisions.
- **India model coverage is partial** — `MIN_TITLE_SUPPORT=5` means rare titles fall back to "Other"/unsupported (API returns 422 for unknown titles).
- **No model retraining endpoint** — models are static artifacts; updating requires the manual release process (retrain → sign → registry bump).

### Platform/deployment
- **Vercel `/tmp` SQLite is ephemeral** — sessions, bulk jobs, audit events vanish per cold start. Acceptable for demo, not production.
- **Cold-start ~4s** model warmup per serverless instance.
- **Serverless concurrency** — bulk 5k rows ~8.7s; sync workers handle one request at a time per instance.
- **Static files routed through Flask** (`vercel.json` catch-all → `wsgi.py`) — no CDN offload.
- **CDN supply-chain surface** — Tailwind/Chart.js/Google Fonts loaded externally (documented in `KNOWN_LIMITATIONS.md`).

### Security (residual, from doc 10 threat table)
- No IP-based login lockout or CAPTCHA (per-username attempt counter only).
- No AV scanning on uploads (zip-bomb/size guards only).
- `history` table is dead schema — no route uses it.
- Ed25519 private-key custody is a manual owner procedure.

### Testing/ops
- No coverage threshold enforced; `bench_perf.py` manual only; no visual-regression baselines.
- No monitoring/alerting wired (plan documented only); no backups/PITR on demo DB.

## Future improvements (PROPOSED — none implemented)

1. **Persistent Postgres on Vercel** — set `ESPS_DATABASE_URL` to Neon/Supabase; zero code change needed.
2. **Move demo off serverless** — Gunicorn + Postgres on a VM/container per `PRODUCTION_DEPLOYMENT_GUIDE.md`.
3. **Real datasets** — replace IBM sample with licensed HR data; expand India coverage beyond one job board.
4. **Model retraining pipeline** — scheduled `train_eval`/`india_pipeline` runs + automated signing + registry bump.
5. **Model drift monitoring** — track prediction distributions vs training; alert on shift.
6. **Auth hardening** — IP-based lockout, CAPTCHA, token rotation on role change, passkeys.
7. **Upload AV scanning** — ClamAV or cloud scanning for bulk files.
8. **Use the `history` table** — wire prediction history for authed users (schema already exists) or drop it.
9. **Performance** — coverage gate in CI, perf regression in `bench_perf`, visual baselines for screenshots.
10. **Frontend** — self-host CDN deps; consider a framework only if interactivity grows.
11. **Horizontal bulk** — queue-based processing (e.g., background worker) for >5k rows or heavier models.
12. **Explainability depth** — SHAP for salary model too (currently attrition only); per-feature India explanations.

## What is deliberately NOT planned

- No microservices split — the modular monolith is the right size.
- No src-layout — rejected in `SOURCE_ARCHITECTURE_AUDIT.md` (path-anchored assets).
- No Kubernetes — overkill for this workload.
