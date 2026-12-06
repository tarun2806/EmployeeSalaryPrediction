# Phase 5 — UX Audit

## Frontend architecture (baseline)

- **Vanilla JS + server-rendered HTML.** `templates/index.html` (534 lines) is a
  single-page app with 5 tabs (Dashboard, Individual Prediction, Bulk Salary
  Planning, Prediction History, Model Information) toggled by `static/script.js`
  (655 lines). `static/history.js` (72 lines) is an IndexedDB wrapper with an
  in-memory fallback. No framework, no build step.
- Styling: Tailwind CSS via CDN JIT script + ~90 lines of custom CSS design tokens
  (dark theme, CSS variables). Chart.js via CDN for two charts.
- Backend: Flask JSON API; all routes already audited in Phases 1–4.

## Features found at baseline

Dashboard (local-data stats + dept chart), individual prediction (standard +
India model variants), 5-step bulk workflow (template → validate → results →
scenario → export), browser-local history (IndexedDB, pagination, search,
per-record delete, clear-all), model info page, health badge.

## Issues found and fixed

| # | Issue | Severity | Fix |
|---|-------|----------|-----|
| 1 | Nav items were `<div>`s — not focusable/activatable by keyboard, no `aria-current` | High (a11y) | Converted to `<button>`; `aria-current="page"` managed in `switchTab` |
| 2 | `@media (max-width:768px)` sidebar rule collided with Tailwind `md:` at exactly 768px → `main` collapsed to 64px, 155px horizontal overflow | High (responsive) | Breakpoint changed to `max-width:767.98px` |
| 3 | `alert()`/`confirm()` for all bulk errors — blocking, no context | Medium | Inline `#bulkError` region (`role="alert"`) + `friendlyError()` status mapping (429/404/503/network) |
| 4 | No client-side pre-validation — NaN/out-of-range sent to API | Medium | `validatePredictPayload()` mirrors backend bounds; backend remains authoritative |
| 5 | Result card hardcoded "Estimated monthly salary" — wrong for annual/India models | High (correctness) | Period-aware `#salPeriodLabel` + monthly/annual equivalent line |
| 6 | p10–p90 range presented without coverage context | Medium | Relabelled "Model range … ~80% target coverage … not a guaranteed range" |
| 7 | Scenario showed all 6 payroll cards at once, monthly-only emphasis | Medium | 4 cards + Native/Monthly/Annual display-period toggle (display-only; all values from API response) |
| 8 | Sortable table headers click-only | Medium (a11y) | `tabindex="0"` + Enter/Space + `aria-sort` |
| 9 | Dropzone not keyboard-operable | Medium (a11y) | `role="button"`, `tabindex`, Enter/Space handler |
| 10 | Satisfaction slider label not associated; radio group unlabeled | Low | `for`/`aria-describedby`, `role="group"` + `aria-labelledby` |
| 11 | No SR announcement of prediction result | Low | `#resultAnnounce` `role="status"` live region |
| 12 | No notice when IndexedDB unavailable | Low | `#historyStorageNote` driven by `LocalHistory.isPersistent()` |
| 13 | Bulk job summaries could not be deleted individually | Low | `LocalHistory.deleteBulk()` + per-row Delete |
| 14 | Model info lacked interval methodology, period, trained date, fingerprint, limitations | Medium | New rows + Interval methodology card + Limitations card (honest, static) |
| 15 | `/api/model` did not expose template column docs or bulk limits | Low | Added `template_columns` (name/required/note) + `bulk_limits` |

## Remaining UX notes

- First visit pays a ~4 s one-time model warmup on `/api/model` + `/api/health`
  (backend model load; measured, documented in FRONTEND_PERFORMANCE_REPORT).
- `confirm()`/`alert()` retained only for destructive history clears and rare
  delete failures — native dialogs are keyboard-accessible; acceptable.
