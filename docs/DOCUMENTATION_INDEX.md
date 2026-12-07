# Documentation Index

## Project Explanation (`docs/project-explanation/`)

Complete source-verified technical reference for the Employee Salary Prediction System.

| # | Document | Covers |
|---|---|---|
| 01 | [Project Overview](01-project-overview.md) | Beginner + engineering explanation, business purpose, workflows |
| 02 | [System Architecture](02-system-architecture.md) | 8 Mermaid diagrams: overall, predict, bulk, scenario, auth, model-loading, DB, deployment |
| 03 | [Frontend Explanation](03-frontend-explanation.md) | SPA structure, tabs, API client, IndexedDB history, responsive/a11y |
| 04 | [Backend Explanation](04-backend-explanation.md) | Factory, blueprints, services, leaf modules, middleware, errors |
| 05 | [API Reference](05-api-reference.md) | All 29 routes + static: method/path/auth/request/validation/response/errors/source |
| 06 | [Machine Learning](06-machine-learning-explanation.md) | Datasets, training, 3 models, prediction math, metrics, artifact security |
| 07 | [Dataset & Preprocessing](07-dataset-and-preprocessing.md) | Data inventory, encoding/scaling, India pipeline, feature engineering |
| 08 | [Model Evaluation](08-model-evaluation.md) | Reported metrics (MAE/RMSE/R²/F1/AUC/coverage), honest interpretation |
| 09 | [Database Explanation](09-database-explanation.md) | 8 tables, migrations, SQLite/PG, Vercel ephemeral DB, retention |
| 10 | [Security Explanation](10-security-explanation.md) | AuthN/Z, CSRF, rate limits, uploads, headers, secrets, threat table |
| 11 | [Bulk & Scenario Workflows](11-bulk-and-scenario-workflows.md) | Upload→process→export pipeline + Decimal scenario formulas |
| 12 | [Testing & Quality](12-testing-and-quality.md) | 232 pytest + E2E/isolation/PG inventory, CI jobs, gaps |
| 13 | [Deployment Explanation](13-deployment-explanation.md) | Vercel serverless, gunicorn prod, 29 env vars, cold start |
| 14 | [Folder Structure](14-folder-structure.md) | Annotated tree + runtime/training/test/deploy classification |
| 15 | [Limitations & Future](15-limitations-and-future-improvements.md) | Verified limits vs proposed improvements |

## Interview Preparation (`docs/interview-preparation/`)

| # | Document | Contents |
|---|---|---|
| 01 | [Project Introduction](01-project-introduction.md) | 30s/1m/3m/5m pitches, STAR examples, challenges |
| 02 | [Project Deep-Dive](02-project-deep-dive.md) | Technical walkthrough for architecture questions |
| 03 | [Python & Flask](03-python-and-flask-questions.md) | ~25 Q&A with source citations |
| 04 | [Machine Learning](04-machine-learning-questions.md) | ~25 Q&A: models, quantile regression, conformal, SHAP, artifacts |
| 05 | [Database & SQL](05-database-and-sql-questions.md) | ~20 Q&A: ORM, migrations, dialects, tenancy |
| 06 | [API & Backend](06-api-and-backend-questions.md) | ~20 Q&A: endpoints, rate limits, CSRF, bulk, middleware |
| 07 | [Security](07-security-questions.md) | ~20 Q&A: auth, sessions, RBAC, uploads, model integrity |
| 08 | [Deployment & DevOps](08-deployment-and-devops-questions.md) | ~20 Q&A: Vercel, gunicorn, CI/CD, env vars |
| 09 | [Project-Specific](09-project-specific-questions.md) | **50 Q&A** about this exact codebase |
| 10 | [Scenario-Based](10-scenario-based-questions.md) | Debugging + design scenarios (implemented vs proposed) |
| 11 | [HR & Behavioral](11-hr-and-behavioral-questions.md) | Behavioral answers, STAR, questions to ask |
| 12 | [Quick Revision](12-quick-revision-notes.md) | Cheat sheet: numbers, key files, top facts, tricky Qs |

## Canonical existing docs (reused, not duplicated)

- `docs/architecture/` — SOURCE_ARCHITECTURE_AUDIT, PROJECT_FOLDER_STRUCTURE_AUDIT, ML_MODEL_ASSET_CLEANUP_AUDIT, CANONICAL_ARCHITECTURE, MODEL_REGISTRY_ARCHITECTURE
- `docs/release/FINAL_PROJECT_HANDOVER.md` — release status + GO/NO-GO
- `docs/{backend,frontend,ml,security,salary,deployment,release}/` — deep-dive canonical docs per subject
- `README.md` — project intro + quickstart
