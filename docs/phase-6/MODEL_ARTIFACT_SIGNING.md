# Model Artifact Signing & Release Integrity

## Current state (honest)

- `models/SHA256SUMS` — SHA-256 manifest over **24 artifacts** (models,
  scalers, encoders, `registry.json`, `legacy_meta.json`, India candidate
  files). Verified at every `load_all()` and in CI via
  `scripts/verify_artifacts.py`.
- The manifest is now **signed** (Ed25519, `models/SHA256SUMS.sig` +
  `models/release.pub`, committed). The private key lives OUTSIDE the repo
  at `~/.esps-release-keys/release.key` on the release machine — it must be
  moved to the owner's secret manager and never committed or deployed.
- Detached-signature **verification is implemented, tested, and ACTIVE**
  (`ml/artifact_signing.py`, Ed25519 via `openssl`, no new Python deps).
  It activates automatically **only when** `models/SHA256SUMS.sig` and
  `models/release.pub` both exist — absence = unsigned bundle (checksum
  gate still enforced). Incomplete bundles fail closed.

## Key management rules

| Key | Where it lives | Committed? |
|---|---|---|
| `release.key` (Ed25519 private) | Release engineer's secret store / CI secret ONLY | **Never** — not in repo, image, or app runtime |
| `release.pub` (public) | `models/release.pub` | Yes — safe to ship |
| `SHA256SUMS.sig` | `models/SHA256SUMS.sig` | Yes — detached signature |

## Release procedure (when a release key exists)

```bash
# one-time, on the release engineer's machine (NOT in CI logs)
python ml/artifact_signing.py keygen --key release.key --pub models/release.pub

# per model release / retrain:
#   1. train → write artifacts → update registry.json → regenerate manifest
#      (run from repo root; paths are ./relative inside models/)
(cd models && find . -type f ! -name SHA256SUMS ! -name '*.sig' \
  ! -name 'release.*' ! -name '.DS_Store' -print0 | sort -z | \
  xargs -0 shasum -a 256) > models/SHA256SUMS
#   2. sign the manifest
python ml/artifact_signing.py sign --manifest models/SHA256SUMS --key release.key
#    → writes models/SHA256SUMS.sig
#   3. commit code + models + release.pub + SHA256SUMS.sig together
#   4. verify before deploy
python scripts/verify_artifacts.py models   # checks signature + all hashes
```

Verification at runtime: `_verify_model_manifest()` checks the signature
first, then every hash; any failure raises → `load_all()` returns False →
API returns `503 MODELS_UNAVAILABLE` (fail closed, no partial model load).

## Integrity properties

- **Path traversal rejected**: manifest entries resolving outside `models/`
  raise before any file is read (tested).
- **Missing artifacts fail**: absent file = verification error.
- **Tamper detected**: verified locally — appended byte to `registry.json`
  produced checksum mismatch (and would produce signature mismatch first in
  a signed bundle).
- **Versioned releases**: `registry.json` pins `active` version + per-version
  `meta_file`; retraining produces a NEW version dir + new manifest —
  rollback = restore previous complete bundle (code + models + manifest +
  signature as one unit).
- **Manifest format**: `sha256  relative/path` lines, `#` comments allowed;
  whitespace-tolerant parser shared by app and CI script.

## Limitations / honest gaps

- ~~No release key~~ — RESOLVED post-integration: keypair generated on the
  release machine; `release.pub` + `SHA256SUMS.sig` committed. **Action for
  owner:** move `~/.esps-release-keys/release.key` into a secret manager and
  restrict file permissions; losing it means future releases need a NEW
  keypair + re-signed manifest (old signatures remain verifiable only with
  the old pubkey, so archive `release.pub` per release).
- `verify_artifacts.py` verifies signature only when sig+pub are present —
  same opt-in semantics as the app (unsigned bundles still pass checksum
  verification; documented, not silently "signed").
- Ed25519 via `openssl` CLI requires `openssl` on PATH (present on macOS,
  Linux, CI runners; add to container image if distroless).
- Signature covers the **manifest**, which covers artifact hashes — a
  two-level chain. Manifest format versioning is implicit (line format);
  bump by regenerating with a `# manifest-version: 2` header if the format
  ever changes.
