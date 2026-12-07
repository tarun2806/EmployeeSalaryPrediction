"""Model registry: version selection, artifact integrity, lazy loading.

Owns the mutable runtime state ``models`` / ``active_version`` / ``active_meta``.
``load_all`` REBINDS active_version/active_meta, so consumers must read them as
``registry.active_version`` at call time — ``from .registry import active_version``
would capture a stale snapshot.
"""
import hashlib
import hmac
import json
import os

import joblib

from .config import ALL_APP_FIELDS, BASE_DIR, MODELS_PATH, REGISTRY_PATH, log

models = {}
active_version = "legacy"
active_meta = {}


def load_registry():
    if REGISTRY_PATH.exists():
        return json.loads(REGISTRY_PATH.read_text())
    return {"active": "legacy", "versions": {"legacy": {"dir": "models"}}}


def active_models_dir():
    reg = load_registry()
    version = os.environ.get("ESPS_MODEL_VERSION") or reg.get("active", "legacy")
    v = reg["versions"].get(version)
    if v is None:
        raise KeyError(f"Unknown model version '{version}'")
    return version, BASE_DIR / v["dir"], v


def active_feature_fields():
    feats = active_meta.get("features")
    if feats:
        return [f for f in ALL_APP_FIELDS if f in feats]
    return ALL_APP_FIELDS


def active_categories():
    return {
        "Gender": sorted(models["le_gender"].classes_.tolist()),
        "Department": sorted(models["le_dept"].classes_.tolist()),
        "Job_Title": sorted(models["le_title"].classes_.tolist()),
    }


# Job-title taxonomy grouping supported titles into families (UI metadata only).
JOB_FAMILIES = {
    "Research Scientist": "Research & Development",
    "Research Director": "Research & Development",
    "Laboratory Technician": "Research & Development",
    "Sales Executive": "Sales",
    "Sales Representative": "Sales",
    "Healthcare Representative": "Sales",
    "Human Resources": "Human Resources",
    "Manager": "Management",
    "Manufacturing Director": "Management",
    "Engineer": "Engineering",
    "Analyst": "Engineering",
    "Accountant": "Finance",
    "HR Specialist": "Human Resources",
}


def _verify_model_manifest():
    """Integrity gate for model artifacts. If models/SHA256SUMS exists, every
    listed file must match its SHA-256 before any pickle is deserialized.
    Pickle is only safe for first-party artifacts; this catches tampering or
    accidental corruption. Missing manifest = verification skipped (dev)."""
    manifest = MODELS_PATH / "SHA256SUMS"
    if not manifest.exists():
        return
    # Optional detached-signature gate: when a signed release bundle is shipped
    # (SHA256SUMS.sig + release.pub present), the manifest itself must verify
    # against the embedded public key BEFORE checksums are trusted. Absence of
    # signature files = unsigned bundle (checksum gate still enforced).
    sig, pub = MODELS_PATH / "SHA256SUMS.sig", MODELS_PATH / "release.pub"
    if sig.exists() or pub.exists():
        if not (sig.exists() and pub.exists()):
            raise ValueError("incomplete signature bundle: need both "
                             "SHA256SUMS.sig and release.pub")
        from ml.artifact_signing import verify_signature
        ok, detail = verify_signature(manifest, sig, pub)
        if not ok:
            raise ValueError(f"model manifest signature invalid: {detail}")
        log.info("Model manifest signature verified (%s)", detail)
    root = MODELS_PATH.resolve()
    checked = 0
    for line in manifest.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        digest, _, rel = line.partition("  ")
        if not rel:
            digest, _, rel = line.partition(" ")
        rel = rel.strip()
        target = (MODELS_PATH / rel).resolve()
        if target != root and root not in target.parents:
            raise ValueError(f"manifest path escapes models dir: {rel}")
        if not target.is_file():
            raise ValueError(f"manifest artifact missing: {rel}")
        actual = hashlib.sha256(target.read_bytes()).hexdigest()
        if not hmac.compare_digest(actual, digest.strip()):
            raise ValueError(f"checksum mismatch: {rel}")
        checked += 1
    log.info("Model manifest verified (%d artifacts)", checked)


def load_all():
    """Lazy-load the ACTIVE model version's artifacts. Returns True on success."""
    global active_version, active_meta
    try:
        version, mdir, vconf = active_models_dir()
    except KeyError:
        log.error("Configured model version unavailable")
        return False
    if models and models.get("_version") == version:
        return True
    models.clear()
    try:
        _verify_model_manifest()
        meta_file = vconf.get("meta_file")
        if meta_file:
            active_meta = json.loads((BASE_DIR / meta_file).read_text())
        else:
            active_meta = {"version": version, "features": ALL_APP_FIELDS}
        if vconf.get("kind") == "india_salary":
            from ml import india_infer
            india_infer._load()  # validates artifacts load
            models["_kind"] = "india_salary"
        else:
            models["_kind"] = "standard"
            for key, fname in [
                ("attr_model", "attr_model.pkl"), ("sal_model", "sal_model.pkl"),
                ("attr_scaler", "attr_scaler.pkl"), ("sal_scaler", "sal_scaler.pkl"),
                ("le_gender", "le_gender.pkl"), ("le_dept", "le_dept.pkl"),
                ("le_title", "le_title.pkl"),
            ]:
                models[key] = joblib.load(mdir / fname)
        active_version = version
        models["_version"] = version
        log.info("Loaded model version '%s' from %s", version, mdir)
        return True
    except Exception:
        log.exception("Failed to load models")
        return False
