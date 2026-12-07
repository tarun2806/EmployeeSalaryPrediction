# Structural Migration Report

Repository reorganization executed after owner approval ("full app" plan).
Goal: clean root directory and proper application packaging **without**
changing behavior, API contracts, model artifacts, or security controls.

## Migration table (old → new)

| Old path | New path | Compatibility mechanism |
|---|---|---|
| `app.py` | `app/main.py` | `app/__init__.py` lazy re-exports preserve `from app import …` |
| `db_models.py` | `app/db_models.py` | imports → `app.db_models` / `from app import db_models` |
| `salary_utils.py` | `app/salary_utils.py` | `from app import salary_utils as su` |
| `python app.py` | `python -m app` | `app/__main__.py` (dev server + `sweep` CLI) |
| `Capstone Project.ipynb` | `research/Capstone Project.ipynb` | none needed — not imported anywhere |
| `Salary_Data.csv` | `data/raw/Salary_Data.csv` | none needed — no code references the path |
| `vercel.json` `src/dest: app.py` | `wsgi.py` | `wsgi.py` exposes the same `app` object |

## Files intentionally NOT moved

- `models/`, `migrations/`, `templates/`, `static/`, `data/`, `ml/`,
  `tests/`, `e2e/`, `scripts/`, `docs/`, `.github/` — already correctly placed.
- `ml_results/` — referenced by app audit endpoints and tests; cosmetic move
  deferred deliberately.
- `history.db`, `instance/`, `.env`, `.venv/` — local-only; preserved on disk,
  never tracked.
- `app/main.py` was **not** split into blueprints/route modules — out of scope
  (architecture rewrite, not restructuring).

## Key compatibility changes

1. **`BASE_DIR` re-anchored.** `app/main.py` and `app/db_models.py` now resolve
   `BASE_DIR` as `Path(__file__).resolve().parent.parent` (repo root), so every
   artifact, manifest, template, static, `.env`, and migration path is
   unchanged. `app/main.py` passes explicit `template_folder`/`static_folder`
   to `Flask()`.
2. **`app/__init__.py` uses PEP 562 lazy `__getattr__`.** Critical correctness
   fix: `migrations/env.py` does `from app.db_models import db`, which executes
   `app/__init__.py`. An eager `from .main import *` there would import
   `app.main` → `create_app()` → a nested `alembic upgrade`, whose
   `EnvironmentContext._remove_proxy` deletes `alembic.context`'s module
   proxies and crashes the *outer* migration run at env.py line 15
   (`context.config` → `AttributeError`, then `KeyError: 'script'`).
   Lazy resolution means `app.db_models`/`app.salary_utils` import without
   creating the Flask app; `from app import app/create_app/…` still works.
3. **`migrations/env.py`** now imports `from app.db_models import db` (was
   `from db_models import db`) — still deliberately avoids the Flask app.
4. **Tests** — 4 files updated: `db_models`/`salary_utils` imports →
   `app.*` paths; monkeypatch targets `app` → `app.main` (the module where the
   functions live). `from app import …` usages unchanged via re-exports.
5. **CI** — import check now `import app, app.db_models, app.salary_utils`;
   bandit path `app.py` → `app/` (+ `scripts/`).
6. **Docs/config** — `python app.py` → `python -m app` in README,
   `.env.example`, `app/main.py` comments; `alembic.ini` comment updated;
   `wsgi.py`/`vercel.json` point at `wsgi.py`; living docs updated to
   `app/db_models.py` / `app/salary_utils.py` paths.

## Things verified unchanged

- All three model registrations (`legacy`, `v2-ibm` active, `india-salary`).
- `models/SHA256SUMS` + Ed25519 signature + `release.pub` — untouched.
- API contracts, public prediction, bulk token flow, IndexedDB history.
- Alembic head `0003_window_end`; fresh/legacy/idempotent paths.
- No dependency changes (one local-venv-only `filelock` bump, not in
  requirements, CI unaffected).

## Git state at time of writing

Renames staged via `git mv` (history preserved): `app.py → app/main.py`,
`db_models.py → app/db_models.py`, `salary_utils.py → app/salary_utils.py`,
`Salary_Data.csv → data/raw/Salary_Data.csv`,
`Capstone Project.ipynb → research/Capstone Project.ipynb`.
New: `app/__init__.py`, `app/__main__.py`. Modified: imports/paths in
`migrations/env.py`, `wsgi.py`, `vercel.json`, 4 test files, 2 workflows,
`alembic.ini`, `.env.example`, README, and doc references.
**Not committed** — awaiting owner approval (Phase 7).
