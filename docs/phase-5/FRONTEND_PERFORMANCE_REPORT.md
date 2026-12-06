# Frontend Performance Report

## Measurements (Playwright, cold context, 1366×900, local Flask)

| Metric | Value |
|--------|-------|
| `loadEventEnd` | ~1.02 s |
| `domContentLoaded` | ~0.79 s |
| `/api/model` first call | **~4.1 s** (one-time model warmup: joblib + SHAP init) |
| `/api/health` first call | ~4.1 s (shares the warmup window) |
| Subsequent navigations | <300 ms (models cached in-process) |

## Asset inventory

| Asset | Size | Notes |
|-------|------|-------|
| `static/script.js` | 51.6 KB | vanilla, no deps |
| `static/history.js` | 3.3 KB | IndexedDB wrapper |
| `templates/index.html` inline CSS | ~46 KB total doc | design tokens + Tailwind utilities |
| Tailwind CDN script | runtime JIT | render-blocking; generates utilities on the fly |
| Chart.js CDN | ~62 KB transfer | only instantiated when charts render |
| Inter font | Google Fonts | `display=swap` |

## Findings

1. **Dominant cost is backend model warmup (~4 s), not frontend.** `/api/model`
   and `/api/health` block `loadModelSchema()`/`checkHealth()` at boot; the page
   shell paints immediately but selects/metrics populate after warmup. This is
   a first-visit-per-process cost; subsequent loads are fast. Mitigation
   options (documented, not implemented): keep-warm probe, deferred schema
   loading with skeleton states, or platform-level min-instances (Phase 6).
2. **No duplicate API calls** — boot fires `/api/model` + `/api/health` once;
   dashboard/history fetch lazily per tab.
3. **Rendering is bounded**: history 20/page, bulk results 25/page, scenario
   rows capped at 200, error tables at 50 — DOM stays small even for 5k-row jobs.
4. **Charts** render only when their tab/result is shown; `Chart` instances are
   destroyed before re-creation (no leak).
5. Third-party CDN deps (Tailwind JIT, Chart.js, Google Fonts) are the only
   external requests — no analytics, no trackers. For production, self-hosting
   Chart.js + font would remove CDN latency/privacy surface (Phase 6 note).
6. `innerHTML` used only for clearing (`= ""`); all dynamic content via
   `textContent`/DOM APIs — no injection cost or risk.

## Changes made for performance

None required beyond correctness fixes — the architecture was already lean.
The 768px layout bug fix also removed a pathological layout at that width.
