"""HR increment-scenario arithmetic (raise planning, not ML prediction).

Pure functions over result rows; all money math uses Decimal via salary_utils.
"""
from decimal import Decimal

from . import salary_utils as su


def _scenario_calc(results, cfg, period="monthly"):
    """Transparent HR increment scenario — arithmetic, NOT an ML prediction.

    ``period`` is the native salary period of the job's Current_Salary values
    ("monthly" or "annual"). All money math uses Decimal; rounding happens once
    at output. Decreases are permitted down to -100% (revised >= 0). The
    function is pure: stored results are never mutated, so re-running a
    scenario never compounds."""
    if period not in ("monthly", "annual"):
        raise ValueError("period must be 'monthly' or 'annual'")
    pct = su.validate_percent(cfg.get("increment_pct", 0), "increment_pct")
    raw_dept = cfg.get("dept_increments") or {}
    if not isinstance(raw_dept, dict) or len(raw_dept) > 100:
        raise ValueError("dept_increments must be an object with at most 100 entries")
    dept_pct = {str(k)[:100]: su.validate_percent(v, "dept_increments")
                for k, v in raw_dept.items()}
    budget = cfg.get("budget")
    cap = cfg.get("cap")
    budget_d = su.to_decimal(budget, "budget") if budget is not None else None
    cap_d = su.to_decimal(cap, "cap") if cap is not None else None

    hundred = Decimal("100")
    rows = []
    cur_native = Decimal("0")      # payroll in the job's native period
    proj_native = Decimal("0")
    dept_totals = {}
    for r in results:
        if r.get("Status") != "ok" or r.get("Current_Salary") is None:
            continue
        cur = su.to_decimal(r["Current_Salary"], "Current_Salary")
        p = dept_pct.get(r.get("Department"), pct)
        revised = cur * (Decimal("1") + p / hundred)
        if revised < 0:
            revised = Decimal("0")  # defensive; pct >= -100 already prevents this
        if cap_d is not None:
            revised = min(revised, cap_d)
        diff_native = revised - cur
        cur_native += cur
        proj_native += revised
        d = dept_totals.setdefault(r.get("Department") or "Unknown",
                                   {"current": Decimal("0"), "projected": Decimal("0"),
                                    "employees": 0})
        d["current"] += cur; d["projected"] += revised; d["employees"] += 1
        # monthly/annual equivalents for consistent cross-period reporting
        cur_m = su.to_monthly(cur, period)
        rev_m = su.to_monthly(revised, period)
        rows.append({**r,
                     "Increment_Pct": float(p),
                     "Revised_Salary": su.money_out(revised),
                     "Period_Diff": su.money_out(diff_native),
                     "Monthly_Diff": su.money_out(rev_m - cur_m),
                     "Annual_Diff": su.money_out((rev_m - cur_m) * su.MONTHS_PER_YEAR)})

    # Equivalent payroll totals: legacy keys are monthly/annual equivalents so
    # labels stay truthful for BOTH periods; native keys carry the job's unit.
    cur_m_total = su.to_monthly(cur_native, period)
    proj_m_total = su.to_monthly(proj_native, period)
    cur_a_total = su.to_annual(cur_native, period)
    proj_a_total = su.to_annual(proj_native, period)
    annual_cost = proj_a_total - cur_a_total
    return {
        "rows": rows,
        "salary_period": period,
        "current_payroll": su.money_out(cur_native),
        "projected_payroll": su.money_out(proj_native),
        "payroll_period": period,
        "current_monthly_payroll": su.money_out(cur_m_total),
        "projected_monthly_payroll": su.money_out(proj_m_total),
        "current_annual_payroll": su.money_out(cur_a_total),
        "projected_annual_payroll": su.money_out(proj_a_total),
        "total_additional_annual_cost": su.money_out(annual_cost),
        "avg_increment_pct": float(pct),
        "department_impact": {k: {"current": su.money_out(v["current"]),
                                  "projected": su.money_out(v["projected"]),
                                  "employees": v["employees"],
                                  # monthly equivalents (legacy key names)
                                  "current_monthly": su.money_out(su.to_monthly(v["current"], period)),
                                  "projected_monthly": su.money_out(su.to_monthly(v["projected"], period)),
                                  # annual equivalents for period-toggle display
                                  "current_annual": su.money_out(su.to_annual(v["current"], period)),
                                  "projected_annual": su.money_out(su.to_annual(v["projected"], period))}
                              for k, v in dept_totals.items()},
        "budget": float(budget_d) if budget_d is not None else None,
        "budget_exceeded": bool(budget_d is not None and annual_cost > budget_d),
        "cap": float(cap_d) if cap_d is not None else None,
        "disclaimer": "HR-configured increment arithmetic only — not an ML prediction of deserved salary.",
    }
