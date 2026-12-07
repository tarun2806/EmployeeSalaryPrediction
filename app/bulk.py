"""Standard-model (IBM-schema) bulk pipeline.

Upload parsing with decompression/size guards, row→payload mapping,
validation, batch prediction, summaries and department aggregates.

``_process_bulk_entries`` calls ``prediction._encode_row`` /
``prediction._predict_row`` through the module so patching the prediction
module propagates here exactly as it did in the monolith.
"""
import io
import math
import threading
import zipfile

import pandas as pd

from . import prediction, registry
from . import salary_utils as su
from .config import (BULK_CONCURRENCY, MAX_BULK_COLS, MAX_BULK_ROWS,
                     MAX_CELL_CHARS, MAX_CONTENT_LENGTH, XLSX_MAX_UNCOMPRESSED,
                     log)
from .errors import _json_error
from .registry import active_categories, models
from .validation import _validate_predict_payload

BULK_SEM = threading.BoundedSemaphore(BULK_CONCURRENCY)

BULK_TEMPLATE_COLUMNS = [
    "Employee_ID", "Employee_Name", "Department", "Job_Title", "Age",
    "Years_Experience", "Years_At_Company", "Current_Monthly_Salary",
    "Gender", "Satisfaction_Level", "Last_Promotion_Years", "Monthly_Hours",
    "City", "Seniority", "Industry",
]
BULK_TEMPLATE_NOTES = {
    "Employee_ID": "Unique employee identifier (required, no duplicates)",
    "Employee_Name": "Display name (optional)",
    "Department": "Must match an active model category",
    "Job_Title": "Must match an active model category",
    "Age": "16-100",
    "Years_Experience": "Total years of experience (used if Years_At_Company empty)",
    "Years_At_Company": "Tenure at company -> model Experience feature",
    "Current_Monthly_Salary": "Optional; enables increment/payroll planning",
    "Gender": "Must match an active model category",
    "Satisfaction_Level": "0.0 - 1.0",
    "Last_Promotion_Years": "Years since last promotion; <=5 maps to Promotion=Yes",
    "Monthly_Hours": "Optional; used only if the active model consumes Hours",
    "City": "Optional for India model; must match a supported city or 'Other'",
    "Seniority": "Optional; entry/mid/senior/lead/manager (auto-derived from experience)",
    "Industry": "Optional; must match a supported industry or 'Other'",
    "Current_Annual_Salary": "India model: annual INR salary (preferred over monthly)",
}


def _check_xlsx_zip(raw):
    """Reject .xlsx files whose zip entries decompress beyond the limit
    (zip-bomb / decompression-bomb guard). Returns error response or None."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            total = sum(i.file_size for i in zf.infolist())
    except zipfile.BadZipFile:
        return _json_error("File could not be parsed", 422, "MALFORMED_FILE")
    if total > XLSX_MAX_UNCOMPRESSED:
        log.warning("Rejected oversized XLSX: uncompressed=%d bytes", total)
        return _json_error("Spreadsheet expands beyond the allowed size", 413, "FILE_TOO_LARGE")
    return None


def _check_df_limits(df):
    """Post-parse structural limits: column count and per-cell string length."""
    if df.shape[1] > MAX_BULK_COLS:
        return _json_error(f"Too many columns (max {MAX_BULK_COLS})", 422, "TOO_MANY_COLUMNS")
    for col in df.columns:
        if isinstance(col, str) and len(col) > MAX_CELL_CHARS:
            return _json_error("Column name too long", 422, "CELL_TOO_LARGE")
    # String-length cap across every cell (astype(str) is vectorised).
    try:
        longest = int(df.astype(str).apply(lambda c: c.str.len().max()).max() or 0)
    except (TypeError, ValueError):
        longest = 0
    if longest > MAX_CELL_CHARS:
        return _json_error(f"Cell content exceeds {MAX_CELL_CHARS} characters", 422, "CELL_TOO_LARGE")
    return None


def _read_upload(file, allow_xlsx=True):
    """Parse uploaded CSV or XLSX into a DataFrame. Returns (df, error_response).

    Trusts neither the browser-supplied filename nor MIME type: the extension
    only selects the parser, magic bytes are verified, and structural limits
    (rows/columns/cell length/decompressed size) are enforced after parsing.
    """
    name = (file.filename or "").lower()
    raw = file.read(MAX_CONTENT_LENGTH + 1)
    if len(raw) > MAX_CONTENT_LENGTH:
        log.warning("Upload rejected: size=%d bytes", len(raw))
        return None, _json_error("File exceeds 5 MB limit", 413, "FILE_TOO_LARGE")
    is_csv = name.endswith(".csv")
    is_xlsx = allow_xlsx and name.endswith(".xlsx")
    if not (is_csv or is_xlsx):
        return None, _json_error("Only .csv and .xlsx files are accepted", 415, "UNSUPPORTED_MEDIA_TYPE")
    # Magic-byte sanity: xlsx is a ZIP (PK); csv must not look like one and must
    # not contain NUL bytes (binary masquerading as text).
    if is_xlsx and not raw.startswith(b"PK"):
        return None, _json_error("File is not a valid .xlsx workbook", 422, "MALFORMED_FILE")
    if is_csv and (raw.startswith(b"PK") or b"\x00" in raw[:8192]):
        return None, _json_error("File does not look like a CSV", 422, "MALFORMED_FILE")
    if is_xlsx:
        zerr = _check_xlsx_zip(raw)
        if zerr:
            return None, zerr
    try:
        if is_csv:
            df = pd.read_csv(io.BytesIO(raw))
        else:
            df = pd.read_excel(io.BytesIO(raw))
    except Exception:
        log.warning("Upload rejected: unparseable %s file", "csv" if is_csv else "xlsx")
        return None, _json_error("File could not be parsed", 422, "MALFORMED_FILE")
    if df is None or len(df) == 0:
        return None, _json_error("File contains no data rows", 422, "EMPTY_FILE")
    if len(df) > MAX_BULK_ROWS:
        return None, _json_error(f"Too many rows (max {MAX_BULK_ROWS})", 413, "TOO_MANY_ROWS")
    lim_err = _check_df_limits(df)
    if lim_err:
        return None, lim_err
    return df, None


def _bulk_row_to_payload(row, idx):
    """Map a spreadsheet row to the model payload. Returns (payload, missing_fields)."""
    def cell(*names):
        for n in names:
            if n in row.index and pd.notna(row[n]) and str(row[n]).strip() != "":
                return row[n]
        return None
    missing = []
    dept = cell("Department")
    title = cell("Job_Title")
    age = cell("Age")
    exp = cell("Years_At_Company", "Years_Experience", "Experience")
    sat = cell("Satisfaction_Level", "Satisfaction")
    gender = cell("Gender")
    for label, val in [("Department", dept), ("Job_Title", title), ("Age", age),
                       ("Experience", exp), ("Satisfaction", sat), ("Gender", gender)]:
        if val is None:
            missing.append(label)
    promo_years = cell("Last_Promotion_Years", "Promotion_Last_5Years")
    if promo_years is not None:
        try:
            promotion = "Yes" if float(promo_years) <= 5 else "No"
        except (TypeError, ValueError):
            promotion = "Yes" if str(promo_years).strip().lower() in ("1", "1.0", "yes", "true") else "No"
    else:
        promotion = "No"
    payload = {
        "Name": str(cell("Employee_Name") or cell("Employee_ID") or f"row-{idx}"),
        "Employee_ID": cell("Employee_ID"),
        "Employee_Name": cell("Employee_Name"),
        "Current_Monthly_Salary": cell("Current_Monthly_Salary", "Salary"),
        "Age": age, "Experience": exp, "Satisfaction": sat,
        "Gender": gender, "Department": dept, "Job_Title": title,
        "Promotion": promotion,
        "Hours": cell("Monthly_Hours", "Average_Monthly_Hours", "Hours"),
    }
    return payload, missing


def _row_is_blank(row):
    """True when every cell in the row is empty/NaN (e.g. ',,,,...' lines)."""
    for v in row:
        if pd.isna(v):
            continue
        if isinstance(v, str) and v.strip() == "":
            continue
        return False
    return True


def _validate_bulk_df(df):
    """Returns (valid_entries, errors, blank_count).

    Each entry: {row_no, payload, emp_id, emp_name, current_salary}.
    Completely empty rows are counted separately as blanks — they are neither
    valid records nor validation errors, and are reported for reconciliation:
    total_rows = valid + invalid + blank."""
    valid, errors = [], []
    blank_count = 0
    seen_ids = set()
    cats = active_categories() if models else {}
    for idx, row in df.iterrows():
        row_no = int(idx) + 2
        if _row_is_blank(row):
            blank_count += 1
            continue
        payload, missing = _bulk_row_to_payload(row, row_no)
        emp_id = payload.get("Employee_ID")
        emp_name = payload.get("Employee_Name") or payload["Name"]
        if emp_id is not None:
            emp_id = str(emp_id).strip()
            if emp_id in seen_ids:
                errors.append({"row": row_no, "EmpID": emp_id, "Employee": emp_name,
                               "error": "duplicate Employee_ID"})
                continue
            seen_ids.add(emp_id)
        if missing:
            errors.append({"row": row_no, "EmpID": emp_id, "Employee": emp_name,
                           "error": "missing required fields: " + ", ".join(missing)})
            continue
        cur = payload.get("Current_Monthly_Salary")
        cur_val = None
        if cur is not None:
            try:
                # Canonical: standard model salaries are MONTHLY (dataset
                # currency). Reject NaN/inf/negative/oversized explicitly.
                cur_val = float(su.to_decimal(cur, "Current_Monthly_Salary"))
            except su.SalaryValidationError as exc:
                errors.append({"row": row_no, "EmpID": emp_id, "Employee": emp_name,
                               "error": str(exc)})
                continue
        # Build a predict payload; _validate_predict_payload enforces categories/ranges.
        pred_payload = {k: payload[k] for k in
                        ("Name", "Age", "Experience", "Satisfaction", "Gender",
                         "Department", "Job_Title", "Promotion")}
        pred_payload["Hours"] = payload.get("Hours") if payload.get("Hours") is not None else 160
        clean, verr = _validate_predict_payload(pred_payload)
        if verr:
            errors.append({"row": row_no, "EmpID": emp_id, "Employee": emp_name,
                           "error": "validation failed"})
            continue
        valid.append({"row_no": row_no, "payload": clean, "emp_id": emp_id,
                      "emp_name": emp_name, "current_salary": cur_val,
                      "department": clean["Department"], "job_title": clean["Job_Title"]})
    return valid, errors, blank_count


def _stats(vals):
    """Mean/median/min/max over numeric values. Empty -> Nones + n=0."""
    import statistics
    clean = [float(v) for v in vals
             if v is not None and math.isfinite(float(v))]
    if not clean:
        return {"mean": None, "median": None, "min": None, "max": None, "n": 0}
    return {"mean": round(sum(clean) / len(clean), 2),
            "median": round(statistics.median(clean), 2),
            "min": round(min(clean), 2), "max": round(max(clean), 2),
            "n": len(clean)}


def _process_bulk_entries(entries):
    results = []
    unit = registry.active_meta.get("salary_unit", "inr_monthly")
    period = su.period_of_salary_unit(unit)
    for e in entries:
        try:
            X = prediction._encode_row(e["payload"])
            risk, sal = prediction._predict_row(X)
            if not math.isfinite(sal) or sal < 0:
                raise ValueError("non-finite or negative model salary")
            est_d = su.to_decimal(sal, "Estimated_Salary")
            cur_d = (su.to_decimal(e["current_salary"], "Current_Salary")
                     if e["current_salary"] is not None else None)
            results.append({
                "row": e["row_no"], "EmpID": e["emp_id"], "Employee": e["emp_name"],
                "Department": e["department"], "Job_Title": e["job_title"],
                "Current_Salary": e["current_salary"],
                "Estimated_Salary": su.money_out(est_d),
                "Salary_Delta": su.money_out(est_d - cur_d) if cur_d is not None else None,
                "Salary_Unit": unit, "Salary_Period": period,
                "Risk": round(risk, 4),
                "Status": "ok", "Model": registry.active_version,
            })
        except Exception:
            log.exception("Bulk row %s prediction failed", e["row_no"])
            results.append({"row": e["row_no"], "EmpID": e["emp_id"], "Employee": e["emp_name"],
                            "Department": e["department"], "Job_Title": e["job_title"],
                            "Current_Salary": e["current_salary"],
                            "Estimated_Salary": None, "Status": "failed",
                            "Error": "prediction failed"})
    return results


def _bulk_summary(results, errors, total, blank_rows=0):
    ok = [r for r in results if r["Status"] == "ok"]
    with_sal = [r for r in ok if r["Current_Salary"] is not None]
    est_stats = _stats([r["Estimated_Salary"] for r in ok])
    cur_stats = _stats([r["Current_Salary"] for r in with_sal])
    unit = registry.active_meta.get("salary_unit", "inr_monthly")
    return {
        "total_rows": total, "processed": len(results), "succeeded": len(ok),
        "failed": len(results) - len(ok), "validation_errors": len(errors),
        "blank_rows": blank_rows,
        # total = succeeded + failed(prediction) + validation_errors + blank
        "reconciles": total == len(ok) + (len(results) - len(ok)) + len(errors) + blank_rows,
        "avg_estimated_salary": est_stats["mean"],
        "avg_current_salary": cur_stats["mean"],
        "median_estimated_salary": est_stats["median"],
        "min_estimated_salary": est_stats["min"],
        "max_estimated_salary": est_stats["max"],
        "employees_with_salary": len(with_sal),
        "salary_unit": unit, "salary_period": su.period_of_salary_unit(unit),
    }


def _dept_stats(results):
    """Aggregate per-department salary stats for summaries/dashboards.
    Contains no per-employee rows."""
    dept = {}
    for r in results:
        if r.get("Status") != "ok":
            continue
        d = dept.setdefault(r.get("Department") or "Unknown",
                            {"n": 0, "est": [], "cur": []})
        d["n"] += 1
        if r.get("Estimated_Salary") is not None:
            d["est"].append(r["Estimated_Salary"])
        if r.get("Current_Salary") is not None:
            d["cur"].append(r["Current_Salary"])
    out = {}
    for k, v in dept.items():
        est, cur = _stats(v["est"]), _stats(v["cur"])
        out[k] = {"employees": v["n"],
                  "avg_estimated_salary": est["mean"],
                  "median_estimated_salary": est["median"],
                  "min_estimated_salary": est["min"],
                  "max_estimated_salary": est["max"],
                  "avg_current_salary": cur["mean"],
                  "median_current_salary": cur["median"],
                  "min_current_salary": cur["min"],
                  "max_current_salary": cur["max"]}
    return out
