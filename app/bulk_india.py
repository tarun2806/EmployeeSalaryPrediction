"""India-model (job-title schema) bulk pipeline.

Separate schema from the standard pipeline: Job_Title resolves through the
india_infer canonical taxonomy, salaries are annual INR, and results carry
p10/p90 bands plus market-observation support levels.
"""
import json
import math
from datetime import timedelta

import pandas as pd
from flask import g, jsonify

from . import bulk, jobs, maintenance, registry
from . import salary_utils as su
from .config import BULK_JOB_TTL_MINUTES, log
from .db_models import BulkJob, db, utcnow
from .security import audit


def _bulk_india_rows(df):
    """Map spreadsheet rows to india-model inputs.

    Returns (entries, errors, blank_count). Salary inputs are canonicalized to
    ANNUAL INR: ``Current_Annual_Salary`` is used as-is; ``Current_Monthly_Salary``
    / ``Salary`` are explicitly treated as MONTHLY INR and converted x12 — the
    column name declares the unit, never the magnitude. Units are recorded on
    each entry so results/exports can label them."""
    from ml import india_infer
    entries, errors = [], []
    blank_count = 0
    seen = set()
    for idx, row in df.iterrows():
        row_no = int(idx) + 2
        if bulk._row_is_blank(row):
            blank_count += 1
            continue
        def cell(*names):
            for n in names:
                if n in row.index and pd.notna(row[n]) and str(row[n]).strip() != "":
                    return row[n]
            return None
        emp_id = cell("Employee_ID")
        emp_id = str(emp_id).strip() if emp_id is not None else None
        name = cell("Employee_Name") or emp_id or f"row-{row_no}"
        if emp_id and emp_id in seen:
            errors.append({"row": row_no, "EmpID": emp_id, "Employee": name, "error": "duplicate Employee_ID"})
            continue
        if emp_id: seen.add(emp_id)
        title = cell("Job_Title", "job_title", "Title")
        if title is None:
            errors.append({"row": row_no, "EmpID": emp_id, "Employee": name, "error": "missing Job_Title"})
            continue
        canon, info, terr = india_infer.resolve_title(title)
        if terr:
            errors.append({"row": row_no, "EmpID": emp_id, "Employee": name, "error": terr})
            continue
        exp = cell("Years_Experience", "Experience", "Years_At_Company")
        exp_f = None
        if exp is not None:
            try:
                exp_f = float(exp)
                if not math.isfinite(exp_f) or not 0 <= exp_f <= 60:
                    raise ValueError
            except (TypeError, ValueError):
                errors.append({"row": row_no, "EmpID": emp_id, "Employee": name,
                               "error": "invalid experience (must be 0-60)"})
                continue
        # Salary: annual preferred; monthly column explicitly converted x12.
        cur_annual = cell("Current_Annual_Salary")
        cur_monthly = cell("Current_Monthly_Salary", "Salary")
        cur_f, cur_src = None, None
        try:
            if cur_annual is not None:
                cur_f = float(su.to_decimal(cur_annual, "Current_Annual_Salary"))
                cur_src = "inr_annual"
            elif cur_monthly is not None:
                cur_f = float(su.to_decimal(cur_monthly, "Current_Monthly_Salary")
                              * su.MONTHS_PER_YEAR)
                cur_src = "inr_monthly_x12"
        except su.SalaryValidationError as exc:
            errors.append({"row": row_no, "EmpID": emp_id, "Employee": name,
                           "error": str(exc)})
            continue
        for label, val in (("City", cell("City", "city")),
                           ("Seniority", cell("Seniority", "seniority")),
                           ("Industry", cell("Industry", "industry_category"))):
            if val is not None and (not isinstance(val, str) and not isinstance(val, (int, float))
                                    or len(str(val)) > 200):
                errors.append({"row": row_no, "EmpID": emp_id, "Employee": name,
                               "error": f"invalid {label}"})
                break
        else:
            entries.append({"row_no": row_no, "emp_id": emp_id, "emp_name": str(name),
                            "title": canon, "family": info["job_family"],
                            "department": info["department"],
                            "city": cell("City", "city"), "experience": exp_f,
                            "seniority": cell("Seniority", "seniority"),
                            "industry": cell("Industry", "industry_category"),
                            "current_salary": cur_f,
                            "current_salary_unit": cur_src or "inr_annual"})
            continue
        continue
    return entries, errors, blank_count


def _bulk_india_validate(df, filename):
    from ml import india_infer
    entries, errors, blanks = _bulk_india_rows(df)
    cats = india_infer.supported_categories()
    return jsonify({
        "filename": filename, "total_rows": int(len(df)),
        "valid_rows": len(entries), "invalid_rows": len(errors),
        "blank_rows": blanks,
        "sample_valid": [{"EmpID": e["emp_id"], "Employee": e["emp_name"],
                          "Job_Title": e["title"], "Department": e["department"]} for e in entries[:10]],
        "errors": errors[:100],
        "supported_departments": cats["Department"],
        "supported_job_titles": cats["Job_Title"],
        "supported_cities": cats["City"][:40],
        "model_version": registry.active_version, "kind": "india_salary",
    })


def _bulk_india_process(df, filename):
    from ml import india_infer
    entries, errors, blanks = _bulk_india_rows(df)
    results = []
    for e in entries:
        try:
            r = india_infer.predict_salary(e["title"], e["experience"], e["city"],
                                           e["seniority"], e["industry"])
            if r.get("error"):
                results.append({"row": e["row_no"], "EmpID": e["emp_id"], "Employee": e["emp_name"],
                                "Department": e["department"], "Job_Title": e["title"],
                                "Current_Salary": e["current_salary"],
                                "Current_Salary_Unit": e.get("current_salary_unit"),
                                "Salary_Unit": "inr_annual", "Salary_Period": "annual",
                                "Status": "failed",
                                "Error": r["error"]})
                continue
            cur = e["current_salary"]
            est = r["salary_annual_inr"]
            if not math.isfinite(est) or est < 0:
                raise ValueError("non-finite model salary")
            est_d = su.to_decimal(est, "Estimated_Salary")
            cur_d = su.to_decimal(cur, "Current_Salary") if cur is not None else None
            results.append({
                "row": e["row_no"], "EmpID": e["emp_id"], "Employee": e["emp_name"],
                "Department": e["department"], "Job_Title": e["title"],
                "City": r.get("city_bucket"), "Current_Salary": cur,
                "Current_Salary_Unit": e.get("current_salary_unit"),
                "Estimated_Salary": su.money_out(est_d),
                "Salary_P10": r["salary_p10_inr"], "Salary_P90": r["salary_p90_inr"],
                "Salary_Delta": su.money_out(est_d - cur_d) if cur_d is not None else None,
                "Salary_Unit": "inr_annual", "Salary_Period": "annual",
                "Support_Level": r["support_level"],
                "Market_Observations": r["market_observations"],
                "Risk": None, "Status": "ok", "Model": registry.active_version,
            })
        except Exception:
            log.exception("India bulk row %s failed", e["row_no"])
            results.append({"row": e["row_no"], "EmpID": e["emp_id"], "Employee": e["emp_name"],
                            "Department": e["department"], "Job_Title": e["title"],
                            "Current_Salary": e["current_salary"], "Status": "failed",
                            "Error": "prediction failed"})
    ok = [r for r in results if r["Status"] == "ok"]
    with_sal = [r for r in ok if r["Current_Salary"] is not None]
    est_stats = bulk._stats([r["Estimated_Salary"] for r in ok])
    cur_stats = bulk._stats([r["Current_Salary"] for r in with_sal])
    summary = {"total_rows": len(df), "processed": len(results), "succeeded": len(ok),
               "failed": len(results)-len(ok), "validation_errors": len(errors),
               "blank_rows": blanks,
               "reconciles": len(df) == len(ok) + (len(results)-len(ok)) + len(errors) + blanks,
               "avg_estimated_salary": est_stats["mean"],
               "median_estimated_salary": est_stats["median"],
               "min_estimated_salary": est_stats["min"],
               "max_estimated_salary": est_stats["max"],
               "avg_current_salary": cur_stats["mean"],
               "employees_with_salary": len(with_sal),
               "salary_unit": "inr_annual", "salary_period": "annual",
               "dept_stats": bulk._dept_stats(results)}
    token, token_hash = jobs._new_job_token()
    job = BulkJob(filename=(filename or "upload")[:255], model_version=registry.active_version,
                  total_rows=len(df), valid_rows=len(entries), invalid_rows=len(errors),
                  results_json=json.dumps(results), errors_json=json.dumps(errors),
                  summary_json=json.dumps(summary),
                  organization_id=g.org_id, created_by=g.user.id if g.user else None,
                  token_hash=token_hash,
                  expires_at=utcnow() + timedelta(minutes=BULK_JOB_TTL_MINUTES))
    db.session.add(job); db.session.commit()
    maintenance._metric_inc("bulk_jobs_created")
    log.info("India bulk job %s (ttl %dm): %s", job.id, BULK_JOB_TTL_MINUTES, summary)
    audit("bulk_job_create", {"job_id": job.id, "total_rows": len(df)})
    return jsonify({"job_token": token, "job_id": job.id, "summary": summary,
                    "expires_in_minutes": BULK_JOB_TTL_MINUTES,
                    "sample_results": results[:10], "sample_errors": errors[:10]})
