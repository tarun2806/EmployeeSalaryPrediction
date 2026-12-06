# Playwright Test Report

## Suite

`e2e/run_phase5.py` — self-contained: spawns the Flask app on a free port with a
temp SQLite DB + seeded admin, runs Chromium via Playwright 1.65.3, saves
screenshots to `docs/phase-5/screenshots/`, exits non-zero on failure.
Run: `.venv/bin/python e2e/run_phase5.py`

`e2e/profile_isolation.py` — two-context IndexedDB isolation + in-memory
fallback verification (11 checks).

## Results

**20/20 E2E checks PASS** (final run):

| Area | Checks |
|------|--------|
| Dashboard | loads, correct title |
| Navigation | keyboard Enter activation, `aria-current` |
| Individual prediction | missing-field client validation blocks submit; valid submit → result; period label correct |
| Model info | version, interval methodology, limitations content |
| Bulk | `.txt` rejected inline; valid CSV → validation counts → processing → results rows |
| Scenario | API-response consistency (native `current_payroll` matches displayed value exactly), annual toggle switches to `current_annual_payroll`, labels update |
| Export | XLSX/CSV hrefs carry job token |
| History | persists across reload; individual delete works |
| Bulk errors | missing-column file surfaces inline |
| Responsive | 320/375/430/768/1024/1366/1920 — zero horizontal overflow |
| Accessibility | label associations, `aria-describedby`, dropzone/sortable-header `tabindex`, focus styling |
| JS health | zero uncaught page errors across the whole run |

**11/11 isolation checks PASS** (see BROWSER_HISTORY_PRIVACY.md).

**Backend regression**: `pytest tests/ -q` → **232 passed, 0 failed**
(96 s, 604 cosmetic warnings) — unchanged from Phase 4 baseline.

## Failures found & fixed during the run

1. `responsive 768px` — pre-existing CSS bug (`max-width:768px` vs Tailwind
   `md:` collision) → fixed, now PASS.
2. `bulk invalid columns` — test selector matched a hidden stat first; fixed
   test to use `:visible` variants. App behavior was already correct.

## Coverage gaps (honest)

- No coverage for: expired/deleted-token UI path (needs job TTL manipulation —
  covered at API level in `tests/test_public_security.py`), rate-limit UI
  (needs 60+ requests), India-model variant UI (requires `ESPS_MODEL_VERSION`
  env — backend covered by `test_india_infer.py`), xlsx upload path in browser
  (API covered), visual-regression diffing (screenshots are evidence, not
  baselines), axe automated scan.
- Screenshots captured: dashboard, predict result, model info, bulk validate,
  bulk results, scenario (annual view), export, history, responsive 375/768/1920.
