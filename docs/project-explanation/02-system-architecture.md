# 02 — System Architecture

Reconstructed from source. Entry point chain: `wsgi.py` → `from app import app` → `app/__init__.py::__getattr__` → `app.main` → `app = create_app()` (module level, `app/main.py:233`).

## 1. Overall system architecture

```mermaid
flowchart TB
    subgraph Client["Browser (single page)"]
        HTML["templates/index.html<br/>static/app.js, history.js"]
    end

    subgraph Vercel["Vercel serverless (demo)"]
        WSGI["wsgi.py → app:app"]
    end

    subgraph Flask["Flask app (composition root: app/main.py)"]
        MW["middleware:<br/>security headers, CORS, ProxyFix,<br/>rate limit, CSRF, audit"]
        BP1["routes/public.py<br/>predict, bulk_predict, model,<br/>analytics, health, ready, /"]
        BP2["routes/auth.py<br/>login/logout/me/switch-org,<br/>org members, admin, audit, metrics"]
        BP3["routes/bulk.py<br/>template/validate/process,<br/>job detail/delete/scenario/export"]
        SVC["services:<br/>prediction, bulk, bulk_india,<br/>scenario, export, jobs, maintenance"]
        LEAF["leaf modules:<br/>config, registry, ratelimit,<br/>security, schema, validation, errors"]
    end

    subgraph ML["ML layer (ml/)"]
        II["india_infer.py<br/>(production inference)"]
        IC["india_common.py<br/>(shared contract)"]
        AS["artifact_signing.py<br/>(Ed25519 verify)"]
        PKLS["joblib .pkl artifacts"]
    end

    subgraph Store["Persistence"]
        DB[("SQLAlchemy → SQLite /tmp<br/>or PostgreSQL")]
        FS[("models/ signed artifacts<br/>ml_results/interval_validation.json")]
    end

    HTML -->|"fetch() JSON"| WSGI
    WSGI --> MW --> BP1 & BP2 & BP3
    BP1 & BP2 & BP3 --> SVC --> LEAF
    SVC --> II --> IC
    SVC --> PKLS
    LEAF --> AS
    SVC --> DB
    SVC --> FS
```

## 2. Individual salary prediction workflow

```mermaid
sequenceDiagram
    participant U as Browser (app.js)
    participant R as routes/public.py:predict
    participant V as validation._validate_predict_payload
    participant P as prediction._predict_row
    participant G as registry.load_all / models{}
    participant M as sklearn artifacts

    U->>R: POST /api/predict {Job_Title, Experience, City, ...}
    R->>R: _rate_limited(PREDICT_RATE_LIMIT=60/min)
    R->>V: validate payload → clean dict or 422
    V-->>R: cleaned fields
    R->>G: load_all() (lazy, once)
    G->>M: joblib.load 7 pkls (standard) or india_infer._load()
    R->>P: _predict_row(clean)
    alt kind == india_salary
        P->>II: india_infer.predict_salary(title, exp, city, ...)
        II-->>P: {salary_annual_inr, p10, p90, ...}
    else standard (legacy/v2-ibm)
        P->>P: _encode_row → le_*.transform, attr_scaler/sal_scaler
        P->>M: attr_model.predict_proba (attrition risk)
        P->>M: sal_model.predict (salary)
        P->>M: shap.TreeExplainer (top features)
    end
    P-->>R: result dict
    R-->>U: 200 JSON {salary, risk_score, explanation, model_version}
```

## 3. Bulk salary prediction workflow

```mermaid
flowchart LR
    A["POST /api/bulk/template"] --> T["xlsx template download"]
    B["POST /api/bulk/validate<br/>(file)"] --> C["bulk._read_upload<br/>zip-bomb guard, pandas parse"]
    C --> D["bulk._validate_bulk_df<br/>row/col/cell limits, per-row errors"]
    E["POST /api/bulk/process<br/>(auth or anon token)"] --> F["_process_bulk_entries<br/>ThreadPoolExecutor BULK_CONCURRENCY=4"]
    F --> G["per-row prediction._predict_row"]
    G --> H[("BulkJob row:<br/>results_json, errors_json,<br/>token_hash, expires_at")]
    H --> I["GET /api/bulk/jobs/&lt;token&gt;<br/>(capability-token auth)"]
    I --> J["POST .../scenario → scenario._scenario_calc"]
    I --> K["GET .../export → export._export_xlsx/csv"]
    L["maintenance.run_cleanup<br/>(scheduled sweep)"] -.->|"expires_at TTL<br/>30 min default"| H
```

## 4. Increment/scenario modelling workflow

```mermaid
flowchart LR
    A["POST /api/bulk/jobs/&lt;token&gt;/scenario<br/>{increment_pct, dept_increments,<br/>budget, cap, period}"] --> B["scenario._scenario_calc(results, cfg)"]
    B --> C["salary_utils.validate_percent<br/>(bounds MIN..MAX_INCREMENT_PCT)"]
    B --> D["per-row: revised = cur * (1 + pct/100)<br/>dept override > global pct<br/>cap applied: min(revised, cap)"]
    D --> E["Decimal aggregates:<br/>current/projected payroll<br/>monthly + annual equivalents<br/>per-department totals"]
    E --> F["budget_exceeded flag<br/>avg_increment_pct"]
    F --> G["stored in BulkJob.scenario_json<br/>returned in job detail + export"]
```

## 5. Authentication and session workflow

```mermaid
sequenceDiagram
    participant C as Client
    participant A as routes/auth.py:login
    participant S as security.py
    participant D as DB sessions table

    C->>A: POST /api/auth/login {username, password, org?}
    A->>S: verify password hash (werkzeug)
    S->>D: check login attempts / lockout (ESPS_LOGIN_MAX_ATTEMPTS=5)
    A->>S: create session → token (secrets), csrf_token
    S->>D: INSERT sessions(token_hash=sha256(token), user_id, org_id, expires_at=now+ESPS_SESSION_HOURS)
    A-->>C: Set-Cookie session + JSON {user, org, csrf_token}
    Note over C,D: subsequent requests send cookie
    C->>A: GET /api/auth/me (login_required)
    A->>S: load_session → hash cookie → DB lookup<br/>check expires_at, last_seen idle timeout
    S-->>A: session or 401
    Note over A,D: mutations require X-CSRF-Token header == session.csrf_token
    A->>D: audit() writes audit_events row
```

## 6. Model loading and inference workflow

```mermaid
flowchart TD
    A["app start → create_app()"] --> B["registry.load_all() (lazy, first request)"]
    B --> C["active_models_dir()<br/>ESPS_MODEL_VERSION or registry.active"]
    C --> D["_verify_model_manifest()<br/>SHA256SUMS exists? → verify each file sha256<br/>SHA256SUMS.sig+release.pub exist? → Ed25519 verify FIRST"]
    D -->|fail| E["raise → load_all returns False<br/>→ routes return 503 model_unavailable"]
    D -->|pass| F{"vconf.kind?"}
    F -->|"india_salary"| G["india_infer._load()<br/>meta.json, preprocess.json,<br/>calibration.json, job_taxonomy.csv,<br/>salary_q10/q50/q90.pkl"]
    F -->|"standard"| H["joblib.load ×7 pkls<br/>attr_model, sal_model, scalers, le_*"]
    G & H --> I["models{} populated, _version set"]
    I --> J["prediction._predict_row uses models{}"]
```

## 7. Database interaction workflow

```mermaid
flowchart LR
    A["create_app()"] --> B["db.init_app(app)<br/>SQLALCHEMY_DATABASE_URI=_db_uri()"]
    B --> C["schema._ensure_schema()<br/>alembic upgrade head OR legacy migrate"]
    C --> D[("tables: organizations, users,<br/>organization_memberships, sessions,<br/>audit_events, history, rate_limits,<br/>bulk_jobs")]
    R["route handlers"] --> Q["db.session / Model.query<br/>org_query() scoping for tenant isolation"]
    Q --> D
    M["maintenance.run_cleanup()<br/>_sweep_expired_jobs()"] -.->|"DELETE expired<br/>sessions/rate_limits/jobs"| D
```

## 8. Deployment architecture

```mermaid
flowchart TB
    subgraph Demo["DEMO (current live)"]
        GH["GitHub main push"] --> VF["Vercel build<br/>@vercel/python, CPython 3.12"]
        VF --> WC["wsgi.py cold start<br/>create_app → _validate_config<br/>requires ESPS_SECRET_KEY"]
        WC --> TMP[("/tmp/history.db<br/>EPHEMERAL — wiped per cold start")]
        WC --> ART["models/ artifacts<br/>bundled in deployment"]
    end
    subgraph Prod["PRODUCTION (documented, not deployed)"]
        GS["git push"] --> GD["gunicorn -c gunicorn.conf.py wsgi:app<br/>preload_app, 3 workers, 60s timeout"]
        GD --> PG[("PostgreSQL via ESPS_DATABASE_URL")]
        GD --> FS2[("repo-local models/, persistent disk")]
    end
```

## Module layering (verified import direction)

```
routes/*  →  services (prediction/bulk/...)  →  leaf modules (config/registry/ratelimit/security/schema/validation/errors)
services  →  ml.india_infer  →  ml.india_common
registry  →  ml.artifact_signing
ml.india_pipeline (dev)  →  ml.india_common   (never imported by app/)
```

No circular imports. `app/__init__.py` uses PEP 562 lazy `__getattr__` so `from app import X` resolves without importing `app.main` (keeps Alembic `env.py` light — it imports `app.db_models` only).
