# Responsive Design Report

## Method

Playwright (`e2e/run_phase5.py`) sets viewport widths and asserts
`documentElement.scrollWidth - innerWidth <= 1` (no horizontal overflow), plus
screenshots at 375/768/1920 px (`docs/phase-5/screenshots/09_responsive_*.png`).

## Results — all PASS

| Viewport | Result | Notes |
|----------|--------|-------|
| 320px | PASS | Nav collapses to horizontal scroll strip; stat cards stack; tables scroll internally |
| 375px | PASS | Screenshot captured |
| 430px | PASS | |
| 768px | PASS (after fix) | **Bug found & fixed**: `@media(max-width:768px)` sidebar rule used `!important` width and collided with Tailwind `md:` at exactly 768px → main column collapsed to 64px, 155px overflow. Changed to `max-width:767.98px` |
| 1024px | PASS | Sidebar + content layout |
| 1366px | PASS | Default desktop |
| 1920px | PASS | Content max-widths keep cards readable; no stretched tables |

## Layout behavior

- ≤767.98px: sidebar becomes a top strip with horizontally scrollable nav
  (`.nav-scroll`); all grids collapse to single column (`grid-cols-1`).
- ≥768px: fixed 240px sidebar + sticky topbar; `xl:` grids (3-col dashboard,
  5-col predict) engage ≥1280px.
- Wide tables (bulk results, scenario, history) are inside `overflow-x-auto`
  wrappers with pagination — no page-level overflow; verified at 320px.
- Stat numbers use `break-words` added to salary/payroll values so ₹1,00,00,000+
  cannot overflow cards.
- Dropzone, segmented toggle, and stepper wrap/reflow; seg-toggle buttons are
  small enough for 320px.

## Not verified manually

Real-device touch testing and browser-zoom (200%) were not performed —
viewport emulation only. Zoom reflow is expected to behave like narrower
viewports since all layouts are fluid.
