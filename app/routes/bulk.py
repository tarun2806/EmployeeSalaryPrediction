"""Bulk blueprint: template download, validate, process, ephemeral job routes.

Bulk jobs are bearer-token capability URLs — the unguessable token IS the
authorization; there is no listing endpoint. All processing is bounded by
BULK_SEM and jobs expire after BULK_JOB_TTL_MINUTES.
"""
import io
import json
from datetime import timedelta

from flask import Blueprint, g, jsonify, request

from .. import (bulk, bulk_india, config, export, jobs, maintenance,
                prediction, registry, scenario)
from .. import salary_utils as su
from ..config import BULK_JOB_TTL_MINUTES, log
from ..db_models import BulkJob, db, utcnow
from ..errors import _json_error
from ..ratelimit import _rate_limited, _rate_subject, rate_allow
from ..registry import active_categories, load_all
from ..security import audit
from ..validation import _err

bp = Blueprint("bulk", __name__)


# ---------------------------------------------------------- bulk salary planning

@bp.route("/api/bulk/template", methods=["GET"])
def bulk_template():
    fmt = request.args.get("format", "csv")
    load_all()
    if fmt == "xlsx":
        from openpyxl import Workbook
        wb = Workbook(); ws = wb.active; ws.title = "Template"
        ws.append(bulk.BULK_TEMPLATE_COLUMNS)
        ws.append(["E001", "Example Employee", (active_categories().get("Department") or ["Engineering"])[0],
                   (active_categories().get("Job_Title") or ["Engineer"])[0], 30, 5, 3, 50000,
                   (active_categories().get("Gender") or ["Male"])[0], 0.7, 2, 160])
        ws2 = wb.create_sheet("Column Guide")
        ws2.append(["Column", "Description", "Required"])
        for c in bulk.BULK_TEMPLATE_COLUMNS:
            ws2.append([export._safe_cell(c), bulk.BULK_TEMPLATE_NOTES.get(c, ""),
                        "yes" if c in ("Department", "Job_Title", "Age", "Years_At_Company", "Gender", "Satisfaction_Level") else "no"])
        bio = io.BytesIO(); wb.save(bio)
        from flask import Response
        return Response(bio.getvalue(), mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": "attachment; filename=salary_template.xlsx"})
    import csv as _csv
    out = io.StringIO(); w = _csv.writer(out)
    w.writerow(bulk.BULK_TEMPLATE_COLUMNS)
    w.writerow(["E001", "Example Employee",
                (active_categories().get("Department") or ["Engineering"])[0],
                (active_categories().get("Job_Title") or ["Engineer"])[0],
                30, 5, 3, 50000,
                (active_categories().get("Gender") or ["Male"])[0], 0.7, 2, 160])
    w.writerow([])
    w.writerow(["COLUMN GUIDE"])
    w.writerow(["Column", "Description", "Required"])
    for c in bulk.BULK_TEMPLATE_COLUMNS:
        w.writerow([c, bulk.BULK_TEMPLATE_NOTES.get(c, ""),
                    "yes" if c in ("Department", "Job_Title", "Age", "Years_At_Company", "Gender", "Satisfaction_Level") else "no"])
    from flask import Response
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=salary_template.csv"})


@bp.route("/api/bulk/validate", methods=["POST"])
def bulk_validate():
    """Parse + validate an uploaded sheet WITHOUT running predictions."""
    if not rate_allow(f"bulkval:{_rate_subject()}", 60, 60):
        return _rate_limited("Rate limit exceeded")
    if not load_all():
        return _json_error("Models unavailable", 503, "MODELS_UNAVAILABLE")
    if "file" not in request.files:
        return _json_error("No file part", 400, "NO_FILE")
    df, err = bulk._read_upload(request.files["file"])
    if err: return err
    if prediction._india_active():
        return bulk_india._bulk_india_validate(df, request.files["file"].filename)
    valid, errors, blanks = bulk._validate_bulk_df(df)
    cats = active_categories()
    return jsonify({
        "filename": request.files["file"].filename,
        "total_rows": int(len(df)),
        "valid_rows": len(valid), "invalid_rows": len(errors),
        "blank_rows": blanks,
        "sample_valid": [{"EmpID": e["emp_id"], "Employee": e["emp_name"],
                          "Department": e["department"], "Job_Title": e["job_title"]}
                         for e in valid[:10]],
        "errors": errors[:100],
        "supported_departments": sorted(cats["Department"]),
        "supported_job_titles": sorted(cats["Job_Title"]),
        "model_version": registry.active_version,
    })


@bp.route("/api/bulk/process", methods=["POST"])
def bulk_process():
    """Validate + predict + store results in an EPHEMERAL token-gated job.
    Nothing is retained beyond the TTL; there is no public job listing."""
    if not rate_allow(f"bulkproc:{_rate_subject()}", config.BULK_RATE_LIMIT, 60):
        return _rate_limited("Bulk processing rate limit exceeded")
    if not load_all():
        return _json_error("Models unavailable", 503, "MODELS_UNAVAILABLE")
    if "file" not in request.files:
        return _json_error("No file part", 400, "NO_FILE")
    df, err = bulk._read_upload(request.files["file"])
    if err: return err
    # Concurrency cap: refuse fast rather than queue unbounded work.
    if not bulk.BULK_SEM.acquire(blocking=False):
        return _json_error("Server busy processing bulk uploads; try again shortly",
                           503, "BUSY")
    try:
        maintenance._sweep_expired_jobs()
        if prediction._india_active():
            return bulk_india._bulk_india_process(df, request.files["file"].filename)
        valid, errors, blanks = bulk._validate_bulk_df(df)
        results = bulk._process_bulk_entries(valid)
        summary = bulk._bulk_summary(results, errors, len(df), blank_rows=blanks)
        summary["dept_stats"] = bulk._dept_stats(results)
        token, token_hash = jobs._new_job_token()
        job = BulkJob(
            filename=(request.files["file"].filename or "upload")[:255],
            model_version=registry.active_version,
            total_rows=len(df), valid_rows=len(valid), invalid_rows=len(errors),
            results_json=json.dumps(results), errors_json=json.dumps(errors),
            summary_json=json.dumps(summary),
            organization_id=g.org_id, created_by=g.user.id if g.user else None,
            token_hash=token_hash,
            expires_at=utcnow() + timedelta(minutes=BULK_JOB_TTL_MINUTES),
        )
        db.session.add(job); db.session.commit()
        maintenance._metric_inc("bulk_jobs_created")
        log.info("Bulk job %s (ttl %dm): %s", job.id, BULK_JOB_TTL_MINUTES, summary)
        audit("bulk_job_create", {"job_id": job.id, "total_rows": len(df)})
        return jsonify({"job_token": token, "job_id": job.id, "summary": summary,
                        "expires_in_minutes": BULK_JOB_TTL_MINUTES,
                        "sample_results": results[:10],
                        "sample_errors": errors[:10]})
    finally:
        bulk.BULK_SEM.release()


@bp.route("/api/bulk/jobs/<string:job_token>", methods=["GET"])
def bulk_job_detail(job_token):
    """Fetch an ephemeral job. The unguessable token IS the authorization;
    there is no listing endpoint, so jobs cannot be enumerated."""
    job = jobs._get_temp_job(job_token)
    if job is None:
        return _json_error("Job not found or expired", 404, "NOT_FOUND")
    return jsonify({
        "id": job.id, "filename": job.filename,
        "created_at": job.created_at.strftime("%Y-%m-%d %H:%M:%S") if job.created_at else None,
        "expires_at": job.expires_at.strftime("%Y-%m-%d %H:%M:%S") if job.expires_at else None,
        "model_version": job.model_version, "total_rows": job.total_rows,
        "valid_rows": job.valid_rows, "invalid_rows": job.invalid_rows,
        "summary": json.loads(job.summary_json) if job.summary_json else None,
        "salary_unit": (json.loads(job.summary_json) or {}).get("salary_unit")
                       if job.summary_json else None,
        "salary_period": su.period_of_salary_unit(
            (json.loads(job.summary_json) or {}).get("salary_unit"))
            if job.summary_json else None,
        "results": json.loads(job.results_json) if job.results_json else [],
        "errors": json.loads(job.errors_json) if job.errors_json else [],
        "scenario": json.loads(job.scenario_json) if job.scenario_json else None,
    })


@bp.route("/api/bulk/jobs/<string:job_token>/scenario", methods=["POST"])
def bulk_job_scenario(job_token):
    """Compute an HR increment scenario for a stored job (arithmetic only)."""
    job = jobs._get_temp_job(job_token)
    if job is None:
        return _json_error("Job not found or expired", 404, "NOT_FOUND")
    data = request.get_json(silent=True) or {}
    results = json.loads(job.results_json) if job.results_json else []
    summary = json.loads(job.summary_json) if job.summary_json else {}
    period = su.period_of_salary_unit(summary.get("salary_unit"))
    try:
        scenario_result = scenario._scenario_calc(results, data, period=period)
        scenario_result["salary_unit"] = summary.get("salary_unit")
    except (TypeError, ValueError) as exc:
        return _err("scenario", str(exc))
    job.scenario_json = json.dumps(scenario_result)
    db.session.commit()
    audit("bulk_job_scenario", {"job_id": job.id})
    return jsonify(scenario_result)


@bp.route("/api/bulk/jobs/<string:job_token>/export", methods=["GET"])
def bulk_job_export(job_token):
    job = jobs._get_temp_job(job_token)
    if job is None:
        return _json_error("Job not found or expired", 404, "NOT_FOUND")
    audit("export", {"job_id": job.id, "format": request.args.get("format", "xlsx")})
    fmt = request.args.get("format", "xlsx")
    results = json.loads(job.results_json) if job.results_json else []
    errors = json.loads(job.errors_json) if job.errors_json else []
    scenario_data = json.loads(job.scenario_json) if job.scenario_json else None
    from flask import Response
    if fmt == "csv":
        return Response(export._export_csv(results, errors, scenario_data), mimetype="text/csv",
                        headers={"Content-Disposition": f"attachment; filename=salary_results_{job.id}.csv"})
    return Response(export._export_xlsx(job, results, errors, scenario_data),
                    mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename=salary_results_{job.id}.xlsx"})


@bp.route("/api/bulk/jobs/<string:job_token>", methods=["DELETE"])
def bulk_job_delete(job_token):
    """Allow the originating browser to delete its ephemeral job early."""
    job = jobs._get_temp_job(job_token)
    if job is None:
        return _json_error("Job not found or expired", 404, "NOT_FOUND")
    db.session.delete(job)
    db.session.commit()
    audit("bulk_job_delete", {"job_id": job.id, "filename": job.filename})
    return jsonify({"message": "Job deleted"})
