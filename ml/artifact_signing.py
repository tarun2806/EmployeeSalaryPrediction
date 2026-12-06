#!/usr/bin/env python3
"""Model-release artifact signing — detached Ed25519 signatures via openssl.

The application ships models/SHA256SUMS (unsigned integrity manifest). This
tool produces/validates a DETACHED signature over that manifest so a release
can be cryptographically bound to a release key without embedding private
key material anywhere.

Key handling rules (enforced by procedure, documented in
 docs/phase-6/MODEL_ARTIFACT_SIGNING.md):
  - release.key (private) lives ONLY in the release engineer's secret store /
    CI secret — NEVER in the repo, image, or app runtime.
  - release.pub (public) MAY be committed to models/ for verification.

Usage:
  python ml/artifact_signing.py keygen --key release.key --pub release.pub
  python ml/artifact_signing.py sign   --manifest models/SHA256SUMS \
                                       --key release.key
  python ml/artifact_signing.py verify --manifest models/SHA256SUMS \
                                       --sig models/SHA256SUMS.sig \
                                       --pub models/release.pub

Requires the `openssl` binary (present on macOS/Linux/CI runners).
Exit code 0 = OK, 1 = failure (fail closed).
"""
import argparse
import subprocess
import sys
from pathlib import Path


def _run(args, **kw):
    return subprocess.run(["openssl"] + args, capture_output=True, text=True, **kw)


def cmd_keygen(a):
    key, pub = Path(a.key), Path(a.pub)
    if key.exists() or pub.exists():
        print("refusing to overwrite existing key material", file=sys.stderr)
        return 1
    r = _run(["genpkey", "-algorithm", "ed25519", "-out", str(key)])
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr); return 1
    r = _run(["pkey", "-in", str(key), "-pubout", "-out", str(pub)])
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr); return 1
    key.chmod(0o600)
    print(f"keypair written: {key} (private, keep secret) / {pub} (public, may commit)")
    return 0


def cmd_sign(a):
    manifest, key, sig = Path(a.manifest), Path(a.key), Path(a.sig)
    if not manifest.is_file():
        print(f"manifest not found: {manifest}", file=sys.stderr); return 1
    if not key.is_file():
        print(f"private key not found: {key}", file=sys.stderr); return 1
    # Ed25519: pkeyutl -rawin signs the message directly (no pre-hash).
    r = _run(["pkeyutl", "-sign", "-rawin", "-inkey", str(key),
              "-in", str(manifest), "-out", str(sig)])
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr); return 1
    print(f"signature written: {sig} (over {manifest.name})")
    return 0


def verify_signature(manifest, sig, pub):
    """Library entry point — returns (ok, detail). Fail-closed."""
    manifest, sig, pub = Path(manifest), Path(sig), Path(pub)
    for p in (manifest, sig, pub):
        if not p.is_file():
            return False, f"missing {p.name}"
    r = _run(["pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(pub),
              "-in", str(manifest), "-sigfile", str(sig)])
    if r.returncode == 0:
        return True, "signature valid"
    return False, (r.stderr or "signature verification failed").strip()


def cmd_verify(a):
    ok, detail = verify_signature(a.manifest, a.sig, a.pub)
    print(("OK  " if ok else "FAIL") + " " + detail)
    return 0 if ok else 1


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("keygen"); k.add_argument("--key", required=True)
    k.add_argument("--pub", required=True); k.set_defaults(fn=cmd_keygen)
    s = sub.add_parser("sign"); s.add_argument("--manifest", required=True)
    s.add_argument("--key", required=True)
    s.add_argument("--sig", default=None)
    s.set_defaults(fn=cmd_sign)
    v = sub.add_parser("verify"); v.add_argument("--manifest", required=True)
    v.add_argument("--sig", required=True); v.add_argument("--pub", required=True)
    v.set_defaults(fn=cmd_verify)
    a = p.parse_args()
    if a.cmd == "sign" and a.sig is None:
        a.sig = str(Path(a.manifest) + ".sig")
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
