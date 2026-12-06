#!/usr/bin/env python3
"""CI/standalone model-artifact verification.

Verifies models/SHA256SUMS exactly like the application's load-time gate:
every listed artifact must exist inside models/, match its SHA-256, and no
path may escape the models directory. Exits non-zero on ANY problem
(fail closed). No Flask/app import required — safe for CI.

Usage: python scripts/verify_artifacts.py [models_dir]
"""
import hashlib
import hmac
import sys
from pathlib import Path


def verify(models_dir):
    root = Path(models_dir).resolve()
    manifest = root / "SHA256SUMS"
    if not manifest.is_file():
        return False, ["SHA256SUMS manifest missing"]
    sig, pub = root / "SHA256SUMS.sig", root / "release.pub"
    if sig.exists() or pub.exists():
        if not (sig.exists() and pub.exists()):
            return False, ["incomplete signature bundle: need both "
                           "SHA256SUMS.sig and release.pub"]
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from ml.artifact_signing import verify_signature
        ok, detail = verify_signature(manifest, sig, pub)
        if not ok:
            return False, [f"manifest signature invalid: {detail}"]
    errors, checked = [], 0
    for lineno, raw in enumerate(manifest.read_text().splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        digest, _, rel = line.partition("  ")
        if not rel:
            digest, _, rel = line.partition(" ")
        rel = rel.strip()
        if not digest or not rel:
            errors.append(f"line {lineno}: unparseable entry")
            continue
        target = (root / rel).resolve()
        if target != root and root not in target.parents:
            errors.append(f"line {lineno}: path escapes models dir: {rel}")
            continue
        if not target.is_file():
            errors.append(f"line {lineno}: artifact missing: {rel}")
            continue
        actual = hashlib.sha256(target.read_bytes()).hexdigest()
        if not hmac.compare_digest(actual, digest.strip()):
            errors.append(f"line {lineno}: checksum mismatch: {rel}")
            continue
        checked += 1
    if errors:
        return False, errors
    return True, [f"verified {checked} artifacts"]


if __name__ == "__main__":
    models_dir = sys.argv[1] if len(sys.argv) > 1 else "models"
    ok, msgs = verify(models_dir)
    for m in msgs:
        print(("OK  " if ok else "FAIL") + " " + m)
    sys.exit(0 if ok else 1)
