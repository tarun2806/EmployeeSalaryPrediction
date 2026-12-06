# Frontend Design System

No framework was introduced — the existing vanilla-JS + Tailwind-CDN + custom
token architecture is preserved (justified: zero build step, small surface,
all Phase 1–4 behavior intact).

## Tokens (unchanged)

CSS variables in `templates/index.html`: `--bg #0b0f14`, `--surface #11161d`,
`--surface-2 #161d27`, `--border #232c38`, `--text #e6eaf0`, `--dim #8b95a5`,
`--faint #5a6472`, `--accent #5b8cff`, `--accent-2 #7c5bff`, semantic
`--green/--red/--amber`. Inter font (400–800).

## Components

- **Layout**: sidebar (desktop) → horizontal scroll nav (mobile ≤767.98px);
  sticky blurred topbar; `main` scroll region.
- **Cards**: `.card` (14px radius, 1px border), `.card-hover` for stat tiles.
- **Buttons**: `.btn` + `primary/ghost/danger`, `btn-sm`; disabled opacity .5.
- **Inputs**: `.input` dark surface, accent focus border; `.field-label` 12px
  semibold dim.
- **Badges**: `.badge-{green,red,blue,amber,gray}` pill.
- **Tables**: `.table-base` — uppercase 11px headers, nowrap cells, hover row,
  `overflow-x-auto` wrappers for small screens.
- **Stepper**: `.stepper`/`.step` (now semantic `<ol>/<li>`).
- **Dropzone**: dashed border, drag highlight, keyboard-operable.
- **NEW `.seg-toggle`**: segmented control for scenario period (native/monthly/
  annual) — border container, active = surface-2 bg.
- **NEW `.sr-only`**: visually-hidden utility for live regions / icon labels.

## Rules followed

- Consistent spacing scale (Tailwind `gap/p/m` utilities), one accent color for
  primary actions, red reserved for errors/destructive.
- `prefers-reduced-motion` collapses animations; `:focus-visible` 2px accent
  outline everywhere.
- No new decorative gradients/animation added; existing salary_banner asset
  untouched.
