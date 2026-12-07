# Integration Decisions

## Strategy used

1. Verified feature branch (`ef9f2f6`) — backups:
   `backup/main-pre-integration` → `251813e`,
   `backup/feature-pre-integration` → `ef9f2f6`.
2. Audited all 8 main-only commits →
   `MAIN_BRANCH_DIVERGENCE_AUDIT.md`: 6 REJECT, 2 ADAPT.
3. Created `integration/canonical-main` from the feature HEAD.
4. Ported the only compatible improvements manually (README demo link +
   deployment facts; `wsgi.py`; canonical docs) — commit `4ff2001`.
5. `git merge -s ours origin/main` → commit `6c979b2`: records original
   main (`251813e`) as ancestor while preserving the verified tree
   exactly (`git diff HEAD^1 HEAD` = empty).
6. Full test suite re-run on the integration tree — all green.
7. Push `integration/canonical-main` → `main` as a fast-forward (no force).

## Why `-s ours` was safe here

The ours-merge discards main's *tree changes*, which is only acceptable
because the audit proved every main-side code change was either (a) part
of the rejected India-only consolidation or (b) superseded UI work, and
the two portable doc improvements were already ported by hand. Original
main history is fully preserved as merge ancestry — nothing is hidden:
the audit doc enumerates every rejected commit and reason.

## What was kept from main

- Live-demo URL + Vercel deployment caveats (adapted into README, with the
  env-var name corrected to `ESPS_TRUSTED_PROXY`).

## What was rejected from main

- India-only model purge (all legacy/v2 artifacts, datasets, ml trainers,
  ~10 test files) — violates multi-model canonical requirement.
- Legacy/demo code-path removal in `app/main.py` — removes required inference
  contract, SHAP path, synthetic data generator.
- Three UI commits — superseded by the Phase 5 frontend rewrite (verified
  by responsive/a11y E2E at 7 viewports).
- `docs/PROJECT_KNOWLEDGE.md` — describes the rejected architecture
  (claims 50 tests, single-model, shap removed); superseded by
  `docs/architecture/`.

## Verification of the merge

- `git merge-base --is-ancestor origin/main HEAD` → true.
- `git diff HEAD^1 HEAD` → empty (tree identical to pre-merge feature tree).
- Feature branch `feature/aurora-phase-1-foundation` untouched and still
  pushed at `ef9f2f6`.
