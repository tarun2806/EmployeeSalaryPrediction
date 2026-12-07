# IP-01 — Project Introduction (elevator pitches)

## 30-second version

> "I built a full-stack employee salary prediction web app — Flask backend, React-free vanilla JS frontend, scikit-learn models, and a real ML engineering pipeline. It predicts salary and attrition risk for individual employees, processes bulk spreadsheet uploads of up to 5,000 rows, models HR raise scenarios with exact decimal arithmetic, and serves three versioned model artifacts behind a SHA-256 + Ed25519 signed registry. It's deployed on Vercel and fully tested — 232 pytest tests, 20 Playwright E2E checks, and a 14-check PostgreSQL compatibility suite."

## 1-minute version

Add: "The interesting engineering parts are the model supply-chain security — every `.pkl` is checksum-verified and the manifest itself is Ed25519-signed before any pickle deserializes, because pickle is arbitrary code execution. I also built a three-version model registry so we can A/B or roll back models at runtime via an env var, and the India model uses quantile regression to return honest p10–p90 salary intervals calibrated with conformal prediction — not fake confidence scores."

## 3-minute version

Add architecture: "I decomposed a 2,600-line Flask monolith into a composition root plus 18 modules and 3 route blueprints — prediction services, bulk pipelines, auth/RBAC, schema management are all separate. The ML boundary is clean: production inference (`india_infer`) never imports the training pipeline. Auth is DB-backed sessions with org-scoped RBAC, CSRF tokens, and DB rate limiting. Bulk jobs use capability tokens so anonymous users can upload without accounts, and everything expires after 30 minutes."

## 5-minute version (detailed)

Walk through: problem → architecture → ML → security → testing → deployment → honest limitations. Use doc 02 diagrams. Emphasize: signed artifacts, three model versions with runtime switching, conformal-calibrated intervals, Decimal-safe payroll arithmetic, ephemeral-DB honesty on Vercel.

## Business problem & solution

- **Problem:** HR teams guess salaries; offers are inconsistent; raise planning is spreadsheet chaos.
- **Solution:** instant benchmark estimates, bulk forecasting, scenario modelling, auditable exports.

## Personal contribution (frame as "I")

- Designed the model registry + signing scheme.
- Built the bulk/scenario/export pipeline.
- Decomposed the monolith (4 phases, all gates green).
- Wrote the security hardening (rate limits, CSRF, upload guards, RBAC).
- Set up the full CI matrix + E2E + PG-compat suite.

## Challenges & solutions

| Challenge | Solution |
|---|---|
| Monolith too big to navigate | 4-phase decomposition, verbatim extraction, AST-verified |
| `india_infer` imported trainer | `india_common.py` shared contract (Phase 4) |
| Pickle = RCE risk | SHA256 manifest + Ed25519 signature, fail-closed |
| Test monkeypatch breakage on split | module-attribute calls + retargeted patch sites |
| Vercel 500 on deploy | missing `ESPS_SECRET_KEY` — fail-closed validation worked as designed |
| Salary float drift in payroll | `Decimal` everywhere in `salary_utils`/`scenario` |

## Technical decisions & trade-offs

- **Flask not FastAPI** — server-rendered single page, simple deploys, team familiarity.
- **No frontend framework** — one page, vanilla JS + IndexedDB keeps it dependency-free.
- **Modular monolith not microservices** — right size for workload.
- **DB-backed rate limits** — survives restarts on Postgres, works on SQLite.
- **Capability tokens for bulk** — anonymous UX without accounts.
- **Vercel for demo, Gunicorn+PG for prod** — honest about serverless limits.

## Limitations & future work

See doc 15. Key honest points: demo datasets, ephemeral DB on Vercel, low attrition F1, static artifacts.
