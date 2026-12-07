"""Single-row prediction: feature encoding, model inference, SHAP explanations.

Owns no mutable state itself — reads ``registry.models`` /
``registry.active_meta`` at call time so ``load_all()`` rebinding stays live.
"""
import numpy as np

from . import registry
from .config import log
from .registry import active_feature_fields, models


def _encode_row(clean):
    g_enc = models["le_gender"].transform([clean["Gender"]])[0]
    d_enc = models["le_dept"].transform([clean["Department"]])[0]
    t_enc = models["le_title"].transform([clean["Job_Title"]])[0]
    p = 1 if clean["Promotion"] == "Yes" else 0
    vals = {
        "Age": clean["Age"], "Gender": g_enc, "Department": d_enc,
        "Job_Title": t_enc, "Experience": clean["Experience"],
        "Satisfaction": clean["Satisfaction"], "Hours": clean.get("Hours", 0), "Promotion": p,
    }
    return np.array([vals[f] for f in active_feature_fields()], dtype=float).reshape(1, -1)


def _predict_row(X_arr):
    risk = float(models["attr_model"].predict_proba(models["attr_scaler"].transform(X_arr))[0][1])
    sal = float(models["sal_model"].predict(models["sal_scaler"].transform(X_arr))[0])
    return risk, sal


def _india_active():
    return bool(models) and models.get("_kind") == "india_salary"


def _shap_explanation(X_arr):
    try:
        import shap
        explainer = shap.TreeExplainer(models["attr_model"])
        sv = explainer.shap_values(models["attr_scaler"].transform(X_arr))
        arr = sv[1] if isinstance(sv, list) else sv
        vals = np.asarray(arr).reshape(-1)
        labels = active_feature_fields()
        order = np.argsort(-np.abs(vals))[:5]
        return [{"feature": labels[i], "impact": round(float(vals[i]), 4)} for i in order]
    except Exception:
        log.exception("SHAP explanation failed")
        return None
