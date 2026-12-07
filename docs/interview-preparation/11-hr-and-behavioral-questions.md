# IP-11 — HR & Behavioral Questions

*Honest, evidence-based answers. Adapt "I" to your actual role.*

## Tell me about yourself / the project

- Lead with the problem: "I built a full-stack salary prediction platform — not just a model, but the whole product: secure auth, bulk HR workflows, scenario modelling, signed model artifacts, and a real test suite."
- Quantify: 232 tests, 3 model versions, 29 API endpoints, deployed live.
- Show range: frontend (vanilla JS/IndexedDB), backend (Flask/SQLAlchemy/Alembic), ML (sklearn/quantile regression/conformal calibration), DevOps (Vercel/GitHub Actions/gunicorn).

## Why this project / what did you learn

- "I wanted to go beyond 'train a model and call it a day' — the hard parts were model supply-chain security (pickle is RCE), honest uncertainty (conformal intervals, not fake confidence), and operational reality (ephemeral DB on serverless, cold starts)."
- Learnings: fail-closed design, Decimal money math, capability-token auth, modular decomposition, honest metrics (documenting that legacy model is weak).

## Challenges you overcame

- **Monolith:** 2,619-line `main.py` → 4-phase decomposition into 18 modules + 3 blueprints, all gates green each phase.
- **ML boundary:** `india_infer` imported the trainer → created `india_common.py` shared contract.
- **Security:** designed SHA256+Ed25519 artifact verification because pickle deserialization is arbitrary code execution.
- **Deployment bug:** Vercel 500 → traced to missing `ESPS_SECRET_KEY`; fail-closed validation worked correctly.

## Teamwork / conflict

- "The project involved phased approvals — I treated each phase as a gated review with full validation (232 tests, 20 E2E, 14 PG checks) before proceeding. When a bulk replace corrupted a dict key, pytest caught it and I fixed it before moving on."

## Handling ambiguity / pressure

- "The audit-first approach: before any refactor I produced a source-verified architecture audit and got explicit approval per phase. For the Vercel 500 I read the actual function logs rather than guessing."

## Weaknesses / growth

- "I initially trusted filename-based assumptions; the audit discipline taught me to verify every claim in source. I also learned that 'it deploys' ≠ 'it runs' — the Vercel build succeeded while the function crashed on missing env."

## Why should we hire you

- "I don't just write code — I build the whole system: security, testing, deployment, docs. I document honestly (including limitations), verify everything with evidence, and I know the difference between a demo and production."

## Questions to ask them

- "What's the stack and team structure for this role?"
- "How do you handle model deployment/retraining in production?"
- "What's your testing/CI bar?"
- "Is this a new build or maintaining existing systems?"

## STAR examples (Situation-Task-Action-Result)

- **Artifact security:** S=pickle RCE risk; T=secure model supply chain; A=SHA256 manifest+Ed25519 sign, fail-closed verify before load; R=24 artifacts verified, tamper→503, CI integrity job green.
- **Monolith decomposition:** S=2,619-line main.py unmaintainable; T=decompose safely; A=4 gated phases, verbatim extraction, AST-verified, monkeypatch-compatible; R=233-line composition root, 232/232 tests each phase.
- **India model intervals:** S=point estimates misleading; T=honest uncertainty; A=3 quantile regressors+conformal calibration; R=p10–p90 bands, 84.6% measured coverage vs 80% target.
- **Vercel outage:** S=site 500ing; T=diagnose; A=read function logs→missing ESPS_SECRET_KEY; R=fail-closed validation confirmed working, env fix, all endpoints 200.
