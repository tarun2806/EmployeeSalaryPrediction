"""Public blueprint: pages, prediction, model info, analytics, probes.

All endpoints are anonymous — no session required. Rate limits and upload
guards are enforced here exactly as in the monolith.
"""
import json
import math

from flask import Blueprint, jsonify, render_template, request

from .. import bulk, bulk_india, config, prediction, registry
from .. import salary_utils as su
from ..config import (BASE_DIR, BULK_REQUIRED_COLUMNS, MAX_BULK_ROWS,
                      MAX_CONTENT_LENGTH, log)
from ..db_models import db
from ..errors import _json_error
from ..ratelimit import _rate_limited, _rate_subject, rate_allow
from ..registry import (JOB_FAMILIES, active_categories, active_feature_fields,
                        load_all, load_registry, models)
from ..validation import _err, _validate_predict_payload

bp = Blueprint("public", __name__)


@bp.route("/")
def home():
    return render_template("index.html")


@bp.route("/api/predict", methods=["POST"])
def predict():
    if not rate_allow(f"predict:{_rate_subject()}", config.PREDICT_RATE_LIMIT, 60):
        return _rate_limited("Prediction rate limit exceeded")
    if not load_all():
        return _json_error("Prediction models unavailable", 503, "MODELS_UNAVAILABLE")
    data = request.get_json(silent=True)
    if prediction._india_active():
        return _predict_india(data)
    clean, err = _validate_predict_payload(data)
    if err:
        return err
    try:
        X_arr = prediction._encode_row(clean)
        risk, sal = prediction._predict_row(X_arr)
        if not math.isfinite(sal) or not math.isfinite(risk) or sal < 0 or not 0 <= risk <= 1:
            raise ValueError("model returned non-finite/out-of-range output")
    except Exception:
        log.exception("Prediction failed")
        return _json_error("Prediction failed", 500, "PREDICTION_ERROR")

    explanation = prediction._shap_explanation(X_arr)

    field_labels = {
        "Age": "Age", "Gender": "Gender", "Department": "Dept",
        "Job_Title": "Title", "Experience": "Tenure",
        "Satisfaction": "Sat", "Hours": "Hours", "Promotion": "Promo",
    }
    return jsonify({
        "risk": round(risk, 4),
        "salary": round(sal, 2),
        "salary_unit": registry.active_meta.get("salary_unit", "inr_monthly"),
        "salary_period": su.period_of_salary_unit(
            registry.active_meta.get("salary_unit", "inr_monthly")),
        "model_version": registry.active_version,
        "feat_imp": models["attr_model"].feature_importances_.tolist(),
        "features": [field_labels[f] for f in active_feature_fields()],
        "explanation": explanation,
        "disclaimer": "Model estimate only — not a causal prediction or employment decision.",
    })


def _predict_india(data):
    """India salary model: annual INR benchmark + quantile range."""
    if not isinstance(data, dict):
        return _json_error("Request body must be a JSON object", 400, "BAD_REQUEST")
    from ml import india_infer
    # Strict type/range validation before touching the model: the infer
    # layer does float() coercion that would otherwise 500 on bad input.
    title = data.get("Job_Title", data.get("job_title"))
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 200:
        return _err("Job_Title", "must be a string up to 200 chars")
    exp_raw = data.get("Experience", data.get("experience_years"))
    exp = None  # infer layer applies its documented default when omitted
    if exp_raw is not None:
        try:
            if isinstance(exp_raw, bool):
                raise ValueError
            exp = float(exp_raw)
            if not math.isfinite(exp) or not 0 <= exp <= 60:
                raise ValueError
        except (TypeError, ValueError):
            return _err("Experience", "must be a number between 0 and 60")
    for key in ("City", "city", "Seniority", "seniority", "Industry", "industry"):
        v = data.get(key)
        if v is not None and (not isinstance(v, str) or len(v) > 200):
            return _err(key, "must be a string up to 200 chars")
    res = india_infer.predict_salary(
        job_title=title,
        experience_years=exp,
        city=data.get("City", data.get("city")),
        seniority=data.get("Seniority", data.get("seniority")),
        industry=data.get("Industry", data.get("industry")),
    )
    if res.get("error"):
        return _json_error(res["error"], 422, "UNSUPPORTED_TITLE")
    try:
        est = float(res.get("salary_annual_inr"))
        if not math.isfinite(est) or est < 0:
            raise ValueError
    except (TypeError, ValueError):
        log.error("India model returned invalid salary")
        return _json_error("Prediction failed", 500, "PREDICTION_ERROR")
    name = data.get("Name", "Anonymous")
    if not isinstance(name, str) or len(name) > 100:
        return _err("Name", "must be a string up to 100 chars")
    res["model_version"] = registry.active_version
    res["name"] = name.strip() or "Anonymous"
    return jsonify(res)


@bp.route("/api/bulk_predict", methods=["POST"])
def bulk_predict():
    if not rate_allow(f"bulk:{_rate_subject()}", config.BULK_RATE_LIMIT, 60):
        return _rate_limited("Bulk analysis rate limit exceeded")
    if not load_all():
        return _json_error("Prediction models unavailable", 503, "MODELS_UNAVAILABLE")

    if "file" not in request.files:
        return _json_error("No file part", 400, "NO_FILE")
    file = request.files["file"]
    if not file or not file.filename:
        return _json_error("No selected file", 400, "NO_FILE")
    if not bulk.BULK_SEM.acquire(blocking=False):
        return _json_error("Server busy processing bulk uploads; try again shortly",
                           503, "BUSY")
    try:
        df, perr = bulk._read_upload(file, allow_xlsx=False)
        if perr:
            return perr

        required = [c for c in BULK_REQUIRED_COLUMNS
                    if c != "Average_Monthly_Hours" or "Hours" in active_feature_fields()]
        missing = [c for c in required if c not in df.columns]
        if missing:
            return _json_error(f"Missing required columns: {', '.join(missing)}", 422, "MISSING_COLUMNS")

        results, errors = [], []
        for idx, row in df.iterrows():
            row_no = int(idx) + 2
            emp_id = row.get("Employee_ID", row_no - 1)
            try:
                payload = {
                    "Name": str(emp_id),
                    "Age": row["Age"], "Gender": row["Gender"],
                    "Department": row["Department"], "Job_Title": row["Job_Title"],
                    "Experience": row["Years_at_Company"],
                    "Satisfaction": row["Satisfaction_Level"],
                    "Hours": row.get("Average_Monthly_Hours", 160),
                    "Promotion": "Yes" if str(row["Promotion_Last_5Years"]).strip() in ("1", "1.0", "Yes", "yes", "True") else "No",
                }
                clean, verr = _validate_predict_payload(payload)
                if verr:
                    errors.append({"row": row_no, "EmpID": emp_id, "error": "validation failed"})
                    continue
                X_arr = prediction._encode_row(clean)
                risk, sal = prediction._predict_row(X_arr)
                if not math.isfinite(sal) or sal < 0:
                    raise ValueError("non-finite model salary")
                results.append({"EmpID": emp_id, "risk": risk,
                                "salary": su.money_out(su.to_decimal(sal, "salary")),
                                "dept": clean["Department"],
                                "salary_unit": registry.active_meta.get("salary_unit", "inr_monthly"),
                                "salary_period": su.period_of_salary_unit(
                                    registry.active_meta.get("salary_unit", "inr_monthly"))})
            except Exception:
                log.exception("Bulk row %s failed", row_no)
                errors.append({"row": row_no, "EmpID": emp_id, "error": "prediction failed"})
    finally:
        bulk.BULK_SEM.release()

    log.info("Bulk predict: %d ok, %d errors", len(results), len(errors))
    unit = registry.active_meta.get("salary_unit", "inr_monthly")
    return jsonify({
        "results": results, "errors": errors,
        "summary": {"total": len(df), "succeeded": len(results), "failed": len(errors)},
        "salary_unit": unit, "salary_period": su.period_of_salary_unit(unit),
    })


# ---------------------------------------------------------- model registry
# NOTE: server-side prediction history was removed (Phase: public access).
# Prediction history is kept in the visitor's browser (IndexedDB) only.

@bp.route("/api/model", methods=["GET"])
def model_info():
    load_all()
    reg = load_registry()
    payload = {
        "active_version": registry.active_version,
        "available_versions": sorted(reg.get("versions", {}).keys()),
        "features": active_feature_fields(),
        "categories": active_categories() if models and not prediction._india_active() else {},
        "kind": "india_salary" if prediction._india_active() else "standard",
        "salary_unit": registry.active_meta.get("salary_unit", "inr_annual" if prediction._india_active() else "inr_monthly"),
        "salary_period": su.period_of_salary_unit(
            registry.active_meta.get("salary_unit", "inr_annual" if prediction._india_active() else "inr_monthly")),
        "dataset": registry.active_meta.get("dataset", "synthetic_demo"),
        "dataset_fingerprint": registry.active_meta.get("dataset_fingerprint"),
        "trained_at": registry.active_meta.get("trained_at"),
        "metrics": registry.active_meta.get("evaluation", {}),
        "caveats": registry.active_meta.get("caveats", []),
        "job_families": ({} if prediction._india_active() else {t: JOB_FAMILIES.get(t, "Other") for t in active_categories().get("Job_Title", [])}),
    }
    if prediction._india_active():
        from ml import india_infer
        payload["categories"] = india_infer.supported_categories()
        payload["job_families"] = {t: (india_infer._load()["title_info"].get(t) or {}).get("job_family", "Other")
                                   for t in payload["categories"]["Job_Title"]}
        payload["features"] = ["Job_Title", "Experience", "City", "Seniority", "Industry"]
        try:
            iv = json.loads((BASE_DIR / "ml_results" / "interval_validation.json").read_text())
            payload["interval"] = {
                "type": "quantile_models_p10_p90_conformal",
                "target_coverage": 0.8,
                "holdout_coverage": iv.get("model_coverage"),
                "holdout_mean_width_inr": iv.get("model_mean_width_inr"),
                "conformal_adjustment_inr": iv.get("conformal_adjustment_inr"),
                "calibration": "split_conformal_abs_nonconformity",
                "note": "Empirical coverage on a held-out temporal split; not a guaranteed interval.",
            }
        except Exception:
            pass
        payload["caveats"] = [
            "India job-market sample (Fliar postings); annual INR benchmark.",
            "Only job titles with >=5 training observations are supported.",
            "Quantile range is not a statistical confidence interval.",
        ]
    # Column guide for bulk uploads — same source the template download uses.
    india_req = {"Job_Title"}
    std_req = {"Department", "Job_Title", "Age", "Years_At_Company",
               "Gender", "Satisfaction_Level"}
    req = india_req if prediction._india_active() else std_req
    payload["template_columns"] = [
        {"name": c, "required": c in req,
         "note": bulk.BULK_TEMPLATE_NOTES.get(c, "")}
        for c in bulk.BULK_TEMPLATE_COLUMNS
    ]
    payload["bulk_limits"] = {"max_file_mb": MAX_CONTENT_LENGTH // (1024 * 1024),
                              "max_rows": MAX_BULK_ROWS,
                              "formats": ["csv", "xlsx"]}
    return jsonify(payload)


# ---------------------------------------------------------- analytics


@bp.route("/api/analytics/summary", methods=["GET"])
def analytics_summary():
    # Server-side history was removed; no tenant data exists to aggregate.
    # Browser-local history lives on the client and is never sent here.
    return jsonify({
        "total": 0, "total_predictions": 0,
        "disclaimer": "No server-side prediction history is stored; "
                      "history is kept privately in your browser.",
    })


# ---------------------------------------------------------- health


@bp.route("/api/health", methods=["GET"])
def health():
    """Liveness-flavored probe: process is up and core deps respond.
    Kept minimal for compatibility — use /api/ready for dependency checks."""
    try:
        load_ok = load_all()
        db_ok = False
        try:
            db_ok = db.session.execute(db.text("SELECT 1")).scalar() == 1
        except Exception:
            log.exception("Health DB check failed")
        return jsonify({
            "status": "ok" if (load_ok and db_ok) else "degraded",
            "models_loaded": bool(models),
            "db_ok": db_ok,
        })
    except Exception:
        log.exception("Health check failed")
        return jsonify({"status": "error"}), 500


@bp.route("/api/ready", methods=["GET"])
def ready():
    """Readiness probe: all dependencies needed to serve requests.
    Returns booleans only — no internals, paths, or error detail."""
    checks = {"database": False, "schema": False, "model_artifacts": False}
    try:
        checks["database"] = db.session.execute(
            db.text("SELECT 1")).scalar() == 1
    except Exception:
        log.exception("Readiness DB check failed")
    try:
        checks["schema"] = "alembic_version" in set(
            db.inspect(db.engine).get_table_names())
    except Exception:
        log.exception("Readiness schema check failed")
    try:
        checks["model_artifacts"] = load_all()
    except Exception:
        log.exception("Readiness model check failed")
    ok = all(checks.values())
    return jsonify({"status": "ready" if ok else "not_ready",
                    "checks": checks}), (200 if ok else 503)
