# Accessibility Audit (WCAG 2.2 AA target)

Method: manual markup review + Playwright keyboard/ARIA assertions
(`e2e/run_phase5.py` "a11y" checks) + code inspection. No automated axe scan was
run — noted as a remaining gap.

## Fixed in Phase 5

| Issue | Fix |
|-------|-----|
| Nav `<div>`s unfocusable, no state | `<button>` elements, `aria-current="page"` toggled in `switchTab`; verified Enter-key activation in E2E |
| Stepper `<div>`s | Semantic `<ol>/<li>` |
| Sortable `<th>` click-only | `tabindex="0"`, Enter/Space handler, `aria-sort` ascending/descending managed |
| Dropzone mouse-only | `role="button"`, `tabindex="0"`, Enter/Space opens file picker |
| Satisfaction slider unassociated | `for` + `aria-describedby="satHint"` |
| Promotion radios unlabeled group | `role="group"` + `aria-labelledby="promoLabel"` |
| Errors not announced | `role="alert"` on `#predictError`/`#bulkError`; `role="status"` live region `#resultAnnounce` announces completed predictions |
| Bulk file confirmation silent | `aria-live="polite"` on `#bulkFileName` |
| Icon-only/decorative glyphs | `aria-hidden="true"` on nav icons/dropzone glyph |
| Table headers lacked scope | `scope="col"` on data tables; sr-only "Actions" headers |
| Storage fallback silent | Visible `#historyStorageNote` |

## Already present (verified)

`lang="en"`, viewport meta, `:focus-visible` 2px accent outline,
`prefers-reduced-motion` collapse, labelled form controls throughout,
`<label for>` on all inputs/selects, semantic `main`/`header`/`aside`/`section`,
`<title>` + per-tab `h2` page titles.

## Known remaining gaps (documented, not fixed)

- `--faint #5a6472` on `--bg #0b0f14` ≈ 3.9:1 — below 4.5:1 for normal text;
  used only for supplementary 9–11px hints. Bumping it would alter the whole
  palette; deferred with recommendation to raise to ~#6b7686 in a design pass.
- Charts (Chart.js canvas) have no data-table alternative / long description —
  dashboard dept chart and feature-importance chart are visual-only.
- No automated axe/Lighthouse a11y scan in CI.
- `confirm()`/`alert()` native dialogs used for destructive clears — accessible
  but not styled.
- Stepper progress is visual; no `aria-current="step"` on active `<li>`.
