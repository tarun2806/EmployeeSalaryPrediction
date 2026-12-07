# GitHub Actions Guide

## Workflows

| File | Name | Jobs |
|---|---|---|
| `.github/workflows/ci.yml` | ci | backend-tests, postgres-tests |
| `.github/workflows/e2e.yml` | e2e | playwright |
| `.github/workflows/security.yml` | security | test, sast, dependency-audit, model-artifact-integrity, secret-scan |

## Triggers

- `push` to **any branch** (feature branches get CI before PR/merge)
- `pull_request` (all branches)

## Required secrets

**None.** All jobs run with `permissions: contents: read`, use throwaway
databases, and need no credentials. This is deliberate: untrusted PR code can
never reach secrets because none exist in CI.

When a release process is approved later, add secrets (e.g. a model-signing
key as `ESPS_SIGNING_KEY`) via repo Settings → Secrets, scoped to a dedicated
release workflow — never to these PR-triggered workflows.

## Action pinning

First-party `actions/*` are pinned to major tags (`@v4`, `@v5`). For
production hardening, pin to commit SHAs:

```bash
# example for checkout
gh api repos/actions/checkout/git/refs/tags/v4 --jq .object.sha
# then: uses: actions/checkout@<sha>  # v4.x.y
```

`gitleaks/gitleaks-action@v2` is third-party — SHA-pin it before release.

## Branch protection (recommended, account-owner action)

Require status checks on PRs to `main`:

- `backend-tests` (ci)
- `postgres-tests` (ci)
- `playwright` (e2e)
- `test`, `sast`, `dependency-audit`, `model-artifact-integrity`, `secret-scan` (security)

Require branches to be up to date; do not allow force-pushes.

## Release gating (future, not implemented)

A separate `release.yml` triggered manually (`workflow_dispatch`) should:

1. Check out the approved tag.
2. Verify artifacts + signature (`verify_artifacts.py` + `artifact_signing.py verify`).
3. Build the deployment artifact (container image or release bundle).
4. Deploy only after manual approval environment.

Do **not** add `push`-triggered deploy jobs — the approved-release model is
manual by requirement.

## Troubleshooting

- **Postgres job fails to connect**: service health check is built in
  (`pg_isready`, 10 retries); if flaky, raise `--health-retries`.
- **Playwright browser download slow**: `python -m playwright install
  --with-deps chromium` installs OS deps; failure usually means runner image
  drift — pin `runs-on` image if needed.
- **pip cache miss**: `cache: pip` keys off requirements files; expected.
