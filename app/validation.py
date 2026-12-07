"""Request payload validation helpers for the prediction API."""
import math

from .errors import _json_error
from .registry import active_categories, active_feature_fields


def _err(field, message):
    return _json_error(f"Invalid '{field}': {message}", 422, "VALIDATION_ERROR")


def _as_int(value, field, lo, hi):
    try:
        if isinstance(value, bool):
            raise ValueError
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError
        v = int(value)
    except (TypeError, ValueError):
        return None, _err(field, "must be an integer")
    if not lo <= v <= hi:
        return None, _err(field, f"must be between {lo} and {hi}")
    return v, None


def _as_float(value, field, lo, hi):
    try:
        if isinstance(value, bool):
            raise ValueError
        v = float(value)
        if not math.isfinite(v):
            raise ValueError
    except (TypeError, ValueError):
        return None, _err(field, "must be a finite number")
    if not lo <= v <= hi:
        return None, _err(field, f"must be between {lo} and {hi}")
    return v, None


def _as_choice(value, field, choices):
    if not isinstance(value, str) or value not in choices:
        return None, _err(field, f"must be one of {sorted(choices)}")
    return value, None


def _validate_predict_payload(data):
    if not isinstance(data, dict):
        return None, _json_error("Request body must be a JSON object", 400, "BAD_REQUEST")

    fields = set(active_feature_fields())
    clean = {}
    name = data.get("Name", "Anonymous")
    if not isinstance(name, str) or len(name) > 100:
        return None, _err("Name", "must be a string up to 100 chars")
    clean["Name"] = name.strip() or "Anonymous"

    age, e = _as_int(data.get("Age"), "Age", 16, 100)
    if e: return None, e
    clean["Age"] = age
    exp, e = _as_int(data.get("Experience"), "Experience", 0, 60)
    if e: return None, e
    clean["Experience"] = exp
    if "Hours" in fields:
        hours, e = _as_int(data.get("Hours"), "Hours", 0, 500)
        if e: return None, e
        clean["Hours"] = hours
    else:
        clean["Hours"] = data.get("Hours", 160)
    sat, e = _as_float(data.get("Satisfaction"), "Satisfaction", 0.0, 1.0)
    if e: return None, e
    clean["Satisfaction"] = sat
    promo, e = _as_choice(data.get("Promotion"), "Promotion", {"Yes", "No"})
    if e: return None, e
    clean["Promotion"] = promo
    cats = active_categories()
    for key in ("Gender", "Department", "Job_Title"):
        val, e = _as_choice(data.get(key), key, set(cats[key]))
        if e: return None, e
        clean[key] = val
    clean["simulate"] = bool(data.get("simulate", False))
    return clean, None
