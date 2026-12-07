# Path & Import Audit

Every path/import surface checked after the `app/` package refactor.
Method: recursive grep for old module names + targeted reads of every
consumer of `app`, `db_models`, `salary_utils`, `BASE_DIR`, templates,
static assets, and deployment configs.

## Import surface — resolved

| Consumer | Before | After | Status |
|---|---|---|---|
| `app/main.py` | `import salary_utils as su`, `from db_models import …` | `from . import salary_utils as su`, `from .db_models import …` | OK |
| `app/db_models.py` | top-level module | package module; `BASE_DIR` = repo root | OK |
| `migrations/env.py` | `from db_models import db` | `from app.db_models import db` | OK — and no longer triggers app creation (lazy `__init__`) |
| `wsgi.py` | `from app import app` | unchanged — `app` re-exported lazily | OK |
| `app/__main__.py` | n/a (was `__main__` block in app.py) | `from .main import app, run_cleanup` | OK |
| tests (12 files use `from app import …`) | `from app import …` | unchanged — works via lazy re-export | OK |
| tests monkeypatching | `import app as appmod` | `import app.main as appmod` (4 files) | OK — patch target must be the defining module |
| e2e harnesses | `from app import app` (subprocess) | unchanged | OK — 20/20 + 11/11 verified |
| CI import check | `import app, db_models, salary_utils` | `import app, app.db_models, app.salary_utils` | OK |
| bandit | `app.py ml/` | `app/ ml/ scripts/` | OK — 0 issues |

## Path surface — resolved

| Reference | Resolution | Status |
|---|---|---|
| `BASE_DIR` (models/, migrations/, .env, ml_results/) | `Path(__file__).parent.parent` in `app/main.py` + `app/db_models.py` → repo root | OK — verified via `MODELS_PATH`, manifest load, sweep |
| `Flask(template_folder, static_folder)` | explicit `BASE_DIR / "templates"`, `BASE_DIR / "static"` | OK — E2E dashboard + static assets pass |
| `alembic.ini` `script_location` | env.py sets/uses `BASE_DIR/migrations`; CLI verified `upgrade head` fresh DB | OK |
| `vercel.json` | `src`/`dest` → `wsgi.py` | OK (JSON valid; live deploy untested — no deploy performed) |
| `gunicorn.conf.py` | docstring → `wsgi:app`; config unchanged | OK |
| Notebook / CSV | `research/`, `data/raw/` — zero code references | OK |
| `history.db` | `app/db_models.py` `__file__`-anchored → repo root (local file preserved) | OK |

## Stale references — remaining (intentional)

- `tests/test_security_hardening.py` probes `/app.py`, `/static/../app.py`
  as *negative* cases — still valid (must 404); file no longer exists.
- Historical audit docs (`docs/salary/`, `docs/ml/`, `docs/backend/`,
  `docs/frontend/`, `docs/release/` — formerly `docs/phase-2..6/`) mention
  old module paths (`app.py`, `db_models.py`, `script.js`) as point-in-time
  records — content intentionally not rewritten.
- `ml_results/*.json` evidence files embed the old `Salary_Data.csv` label —
  historical audit evidence, not rewritten.

## Nested-Alembic hazard (found & fixed during validation)

`from app.db_models import db` executes `app/__init__.py`. With an eager
`from .main import *`, that import chain reached `app = create_app()` →
`command.upgrade` → nested `EnvironmentContext`, whose cleanup deleted
`alembic.context` proxies → outer `env.py` crashed
(`AttributeError: context.config`, `KeyError: 'script'`).
**Fix:** lazy `__getattr__` in `app/__init__.py` — `app.db_models` and
`app.salary_utils` import without loading `app.main` (verified:
`'app.main' in sys.modules` → `False`). `alembic upgrade head` on a fresh
SQLite DB now exits 0.
