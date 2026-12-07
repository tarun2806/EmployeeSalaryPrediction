# Main Branch Divergence Audit

Merge-base: `4e7fe62` (feat(phase4)). `origin/main` = `251813e` has **8 commits**
not on the feature branch. Feature branch HEAD at audit time: `ef9f2f6`
(4 integration commits on top of merge-base: `05ef1fe`, `3b287d9`, `65b8e94`,
`fcd0788`, `ef9f2f6` — five including the CI-trigger fix).

Dispositions: **KEEP** = compatible improvement ported · **ADAPT** = useful,
requires changes · **REJECT** = incompatible / superseded · **REVIEW** = needs
evidence.

## Commit-by-commit

### `e976efc` — chore(final): India-only consolidation — REJECT

Deleted: all legacy model artifacts (`models/*.pkl` scalers/encoders),
all `models/v2/*`, `models/registry.json` reduced to india-only,
`Salary_Data.csv`, `data/employee_attrition_data.csv`,
`data/ibm_hr_attrition.csv`, `data/india_salary_benchmarks_2026_sample.csv`,
`ml/datasets.py`, `ml/train_eval.py`, `ml_results/metrics_*.json`,
`train.py`, notebook cell, and gutted ~10 test files (removed legacy/v2
coverage). 36 files, −17,046 lines.

**Why rejected:** directly violates the canonical requirement — multi-model
registry with legacy + v2-ibm + india-salary versions, artifact manifest
over all of them, and the test coverage that proves it. The India model
remains supported inside our registry (`india-salary` version entry).

### `ed43b3d` — feat(ui): model overview page, light neon theme — REJECT (superseded)

Rewrote `templates/index.html` (−254/+), `static/script.js`, added 4 lines
to `app/main.py`. Built on the India-only single-model backend and pre-Phase-5
frontend. Phase 5 already delivered model-info transparency, responsive
layout (verified 320–1920 px), accessibility, and E2E coverage on the
multi-model frontend. Porting would regress a11y/responsive work and break
against the registry-driven `/api/model` payload.

### `8488c94` — refactor: remove demo/legacy code paths — REJECT

Removed ~418 lines of `app/main.py` (legacy/v2 feature fields, categories,
encoders, SHAP path, standard bulk pipeline), deleted
`ml/synthetic_generator.py`, `data/synthetic/*`, `data/raw/
employee_attrition_data.csv`, shap from requirements, `.env.example` entries.
India-only `MODEL_UNSUPPORTED` fallbacks added.

**Why rejected:** removes the multi-model inference contract, synthetic
dataset generator used by `ml/` reproducibility, and SHAP explanations for
the attrition model — all required by the canonical architecture. Shap is
still a live dependency here (`app/main.py:_shap_explanation`).

### `0b88048` — fix(ui): viewport height + predict context cards — REJECT (superseded)

Templates-only change (+32/−1) fixing viewport fill and adding context
cards on the India-only layout. Phase 5's rewritten `index.html` passed
responsive E2E at all seven viewports with zero horizontal overflow; the
specific nesting/height bugs do not exist in the canonical template
(different DOM structure). Documented as reviewed-and-superseded.

### `99c5357` — fix(ui): repair broken div nesting — REJECT (superseded)

Templates-only (−38/+5) fixing a div-nesting bug in the India-only markup.
Same reasoning: canonical template was rewritten in Phase 5 and verified;
the buggy markup no longer exists.

### `e832a93` — docs: add live demo link to README — ADAPT → ported

Adds the Vercel live-demo URL. Ported into our README (the deployment
itself remains the owner's existing Vercel instance — we do not deploy).

### `10fc990` — docs: refresh README for live deployment — ADAPT → ported (partial)

Adds pages table, stack updates, "Deployment" section (Vercel auto-deploy,
`/tmp` SQLite ephemerality, `ESPS_TRUST_PROXY` note). Ported the durable
facts (demo URL, Vercel caveats) into our README/phase-6 docs — **but not**
the `ESPS_TRUST_PROXY` variable name (our code uses `ESPS_TRUSTED_PROXY`;
their README was inconsistent with their own `.env.example`) and not the
"50 tests"/India-only descriptions, which are inaccurate for this tree.

### `251813e` — docs: add complete technical project reference — REJECT

`docs/PROJECT_KNOWLEDGE.md` (196 lines) describes the **India-only**
architecture as canonical: claims 50 tests, single-model registry,
shap-removed, India-only datasets. Every structural claim is wrong for the
canonical tree and would mislead future work. Our `docs/architecture/`
series supersedes it. Not ported.

## Summary

| Disposition | Commits |
|---|---|
| REJECT | e976efc, ed43b3d, 8488c94, 0b88048, 99c5357, 251813e |
| ADAPT (ported) | e832a93, 10fc990 (facts only, corrected) |

**Net effect on tree:** only README updates carried over. No code, model,
test, or config change from main is retained — every code change on main
was part of the rejected India-only consolidation or superseded UI work.
Original main history is preserved via ancestry merge (see
INTEGRATION_DECISIONS.md); nothing is force-pushed or rewritten.
