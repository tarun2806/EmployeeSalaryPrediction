"""Bulk-job export renderers: CSV and XLSX workbooks.

``_safe_cell`` guards against spreadsheet formula injection in text cells.
"""
import io


def _safe_cell(v):
    """Prevent spreadsheet formula injection in exported text cells."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):
        return "'" + v
    return v


def _export_headers(results):
    """Result-sheet columns; Salary_Unit/Salary_Period included when present."""
    base = ["EmpID", "Employee", "Department", "Job_Title", "Current_Salary",
            "Estimated_Salary", "Salary_Delta"]
    if any(r.get("Salary_Unit") for r in results):
        base += ["Salary_Unit", "Salary_Period"]
    if any(r.get("Salary_P10") is not None for r in results):
        base += ["Salary_P10", "Salary_P90"]
    base += ["Risk", "Status"]
    return base


def _export_xlsx(job, results, errors, scenario):
    """Build an .xlsx workbook: Results / Dept Summary / Scenario / Errors."""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Salary Results"
    headers = _export_headers(results)
    ws.append([_safe_cell(h) for h in headers])
    for r in results:
        ws.append([_safe_cell(r.get(h)) for h in headers])
    ws2 = wb.create_sheet("Department Summary")
    ws2.append(["Department", "Employees", "Avg_Estimated_Salary",
                "Median_Estimated_Salary", "Min_Estimated_Salary",
                "Max_Estimated_Salary", "Avg_Current_Salary",
                "Median_Current_Salary"])
    dept = {}
    for r in results:
        if r["Status"] != "ok":
            continue
        d = dept.setdefault(r["Department"], {"n": 0, "est": [], "cur": []})
        d["n"] += 1; d["est"].append(r["Estimated_Salary"])
        if r["Current_Salary"] is not None: d["cur"].append(r["Current_Salary"])
    import statistics
    for k, v in dept.items():
        est = [x for x in v["est"] if x is not None]
        cur = [x for x in v["cur"] if x is not None]
        ws2.append([_safe_cell(k), v["n"],
                    round(sum(est) / len(est), 2) if est else None,
                    round(statistics.median(est), 2) if est else None,
                    round(min(est), 2) if est else None,
                    round(max(est), 2) if est else None,
                    round(sum(cur) / len(cur), 2) if cur else None,
                    round(statistics.median(cur), 2) if cur else None])
    if scenario:
        ws3 = wb.create_sheet("Increment Scenario")
        period = scenario.get("salary_period") or "monthly"
        ws3.append(["Metric", "Value", "Unit/Note"])
        for k, note in (("current_payroll", f"per-{period}"),
                        ("projected_payroll", f"per-{period}"),
                        ("current_annual_payroll", "annual"),
                        ("projected_annual_payroll", "annual"),
                        ("total_additional_annual_cost", "annual"),
                        ("avg_increment_pct", "percent"),
                        ("budget_exceeded", "boolean")):
            ws3.append([k, scenario.get(k), note])
        ws3.append([])
        ws3.append(["Department", f"Current_{period.title()}", f"Projected_{period.title()}", "Employees"])
        for k, v in (scenario.get("department_impact") or {}).items():
            ws3.append([_safe_cell(k), v.get("current"), v.get("projected"), v["employees"]])
    if errors:
        ws4 = wb.create_sheet("Validation Errors")
        ws4.append(["Row", "EmpID", "Employee", "Error"])
        for e_ in errors:
            ws4.append([e_.get("row"), _safe_cell(e_.get("EmpID")), _safe_cell(e_.get("Employee")), _safe_cell(e_.get("error"))])
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def _export_csv(results, errors, scenario):
    import csv as _csv
    out = io.StringIO()
    w = _csv.writer(out)
    headers = _export_headers(results)
    w.writerow(headers)
    for r in results:
        w.writerow([_safe_cell(r.get(h)) for h in headers])
    if scenario:
        period = scenario.get("salary_period") or "monthly"
        w.writerow([])
        w.writerow(["SCENARIO", f"salary_period={period}",
                    f"salary_unit={scenario.get('salary_unit') or ''}"])
        for k in ("current_payroll", "projected_payroll", "current_annual_payroll",
                  "projected_annual_payroll", "total_additional_annual_cost",
                  "current_monthly_payroll", "projected_monthly_payroll",
                  "avg_increment_pct", "budget_exceeded"):
            w.writerow(["SCENARIO", k, scenario.get(k)])
    if errors:
        w.writerow([])
        w.writerow(["VALIDATION ERRORS"])
        w.writerow(["Row", "EmpID", "Employee", "Error"])
        for e_ in errors:
            w.writerow([e_.get("row"), e_.get("EmpID"), e_.get("Employee"), e_.get("error")])
    return out.getvalue()
