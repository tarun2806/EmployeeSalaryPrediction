# 01 — Project Overview

*Source-verified against the repository at commit `dcce3af` (main). All claims cite implementation files.*

## Beginner explanation

This project is a **web application that predicts employee salaries**. A user opens a page, fills in details about an employee (job title, experience, city, gender, etc.), clicks predict, and the app returns an estimated salary — plus, for the US-demo model, an attrition-risk score and an AI explanation of which features mattered most.

It also supports **bulk mode**: an HR team uploads a spreadsheet of many employees and gets a salary forecast for every row, then can model "what if everyone gets a 10% raise?" scenarios and export the results to Excel/CSV.

Under the hood it is a **Flask (Python) web app** serving a single-page HTML/JS frontend, backed by **scikit-learn models** stored as signed `.pkl` artifacts, a **SQLAlchemy** database (SQLite locally, PostgreSQL in production), and **Alembic** migrations.

## Engineering explanation

A production-grade, security-hardened Flask monolith-decomposed application:

- **Composition root:** `app/main.py` (233 lines) — `create_app()` factory, middleware, blueprint registration.
- **Service layer:** `app/{prediction,bulk,bulk_india,scenario,export,jobs,maintenance}.py`.
- **Leaf modules:** `app/{config,errors,registry,ratelimit,security,schema,validation}.py`.
- **Route blueprints:** `app/routes/{public,auth,bulk}.py` — 29 routes + static.
- **ML runtime:** `ml/india_infer.py` + `ml/india_common.py` + `ml/artifact_signing.py` (production inference path only).
- **ML dev:** `ml/{india_pipeline,train_eval,datasets,synthetic_generator,phase3_audit}.py`.
- **Model registry:** `models/registry.json` selects among `legacy`, `v2-ibm` (active default), `india-salary`; every artifact SHA-256-verified and Ed25519-signature-verified at load.

## Business purpose

| Question | Answer (verified) |
|---|---|
| Problem | Salary estimation for hiring budgeting, compensation benchmarking, attrition risk triage, and HR raise planning. |
| Users | Anonymous public users (predict), authenticated org members (bulk, history, scenario, export), HR admins (member management), super-admins (org/user admin, audit, metrics). |
| Inputs | Single prediction form fields; CSV/XLSX bulk uploads (≤5 MB, ≤5,000 rows, ≤100 cols); scenario config (increment %, per-dept overrides, budget, cap). |
| Outputs | Salary estimate (+attrition risk, SHAP explanation for standard models; INR annual + p10/p90 quantile range for India model); bulk result tables; XLSX/CSV exports; audit events; health/readiness probes. |
| Use cases | Comp band sanity-check, offer-letter benchmarking, bulk payroll planning, raise-scenario modelling. |
| Limitations | Predictions are statistical estimates from limited datasets (IBM HR sample is *fictional demo data*; India model trained on ~13k Fliar postings sample); `legacy` salary model honestly reports ~zero holdout skill (`legacy_meta.json`); Vercel serverless is demo-only (ephemeral `/tmp` SQLite, cold-start ~4s model load). |
| Technically interesting | Signed model-artifact supply chain (SHA256SUMS + Ed25519, fail-closed), three-version model registry with runtime switching, quantile-regression salary intervals with conformal calibration, capability-token anonymous bulk jobs, multi-tenant RBAC with org scoping, zip-bomb-hardened XLSX parsing. |

## Actual workflows

- **Predict:** `POST /api/predict` → `app/routes/public.py:predict` → `app/prediction.py:_predict_row` → `models["sal_model"]`/`["attr_model"]` (standard) or `ml/india_infer.predict_salary` (india) → JSON.
- **Bulk:** `POST /api/bulk/process` → `app/routes/bulk.py:bulk_process` → `app/bulk.py:_process_bulk_entries` (thread pool, `BULK_CONCURRENCY`) → per-row `_predict_row` → `BulkJob` row + ephemeral token → `GET /api/bulk/jobs/<token>` → export via `app/export.py`.
- **Scenario:** `POST /api/bulk/jobs/<token>/scenario` → `app/scenario.py:_scenario_calc` — pure `Decimal` arithmetic, *not* ML.
- **Auth:** `POST /api/auth/login` → `app/security.py` session token (SHA-256 hashed, DB-backed) → `login_required`/`role_required` decorators on protected routes.

## What is NOT in this project

- No frontend framework (no React/Vue) — single `templates/index.html` + vanilla JS.
- No Dockerfile (deployment is gunicorn/systemd or Vercel serverless).
- No real-time streaming, no model retraining endpoint, no user-facing model management.
- `PredictionHistory`/`history` table exists in schema but **no route reads or writes it** (verified — dead table kept for schema compatibility).
