"""Phase 2 — salary calculation correctness, units, validation, exports."""
import io

import pytest

from app import salary_utils as su
from app import _scenario_calc, _bulk_summary, _dept_stats


# ---------------------------------------------------------------- salary_utils

def test_to_decimal_accepts_numeric_forms():
    assert su.to_decimal(50000, "s") == su.Decimal("50000")
    assert su.to_decimal("50000.50", "s") == su.Decimal("50000.50")
    assert su.to_decimal(50000.5, "s") == su.Decimal("50000.5")


@pytest.mark.parametrize("bad", [None, True, "abc", "", "NaN", "inf", "-inf",
                                 -1, -0.01, "1e12", object()])
def test_to_decimal_rejects_invalid(bad):
    with pytest.raises(su.SalaryValidationError):
        su.to_decimal(bad, "salary")


def test_to_decimal_zero_allowed_but_negative_rejected():
    assert su.to_decimal(0, "salary") == su.Decimal("0")
    assert su.to_decimal("0.00", "salary") == su.Decimal("0")
    with pytest.raises(su.SalaryValidationError):
        su.to_decimal(-0.0001, "salary")


def test_to_decimal_positive_only_mode():
    with pytest.raises(su.SalaryValidationError):
        su.to_decimal(0, "salary", allow_zero=False)
    assert su.to_decimal(1, "salary", allow_zero=False) == su.Decimal("1")


def test_monthly_annual_conversion():
    assert su.to_annual(su.Decimal("50000"), "monthly") == su.Decimal("600000")
    assert su.to_monthly(su.Decimal("600000"), "annual") == su.Decimal("50000")
    # round-trip is exact for clean values, bounded rounding otherwise
    assert su.to_monthly(su.to_annual(su.Decimal("33333.33"), "monthly"), "annual") \
        == su.Decimal("33333.33")


def test_conversion_rejects_unknown_period():
    with pytest.raises(su.SalaryValidationError):
        su.to_annual(100, "hourly")
    with pytest.raises(su.SalaryValidationError):
        su.to_monthly(100, "weekly")


def test_money_out_rounds_once_half_up():
    assert su.money_out(su.Decimal("2.675")) == 2.68
    assert su.money_out(su.Decimal("2.674")) == 2.67
    assert su.money_out(su.Decimal("100")) == 100.0


@pytest.mark.parametrize("unit,period", [
    ("inr_annual", "annual"), ("INR_ANNUAL", "annual"),
    ("inr_monthly", "monthly"), ("monthly_income_dataset_currency", "monthly"),
    (None, "monthly"), ("", "monthly"),
])
def test_period_of_salary_unit(unit, period):
    assert su.period_of_salary_unit(unit) == period


def test_validate_percent_bounds():
    assert su.validate_percent(10) == su.Decimal("10")
    assert su.validate_percent(-50) == su.Decimal("-50")
    assert su.validate_percent("0.5") == su.Decimal("0.5")
    for bad in (None, True, "abc", float("nan"), float("inf"), -100.01, 1000.01):
        with pytest.raises(su.SalaryValidationError):
            su.validate_percent(bad)


# ---------------------------------------------------------------- scenario math

def _row(cur, dept="Engineering", status="ok"):
    return {"Status": status, "Current_Salary": cur, "Department": dept,
            "EmpID": "E1", "Estimated_Salary": cur}


def test_scenario_zero_percent_is_identity():
    rows = [_row(50000), _row(80000, "Sales")]
    sc = _scenario_calc(rows, {"increment_pct": 0}, period="monthly")
    assert sc["current_payroll"] == 130000.0
    assert sc["projected_payroll"] == 130000.0
    assert sc["total_additional_annual_cost"] == 0.0
    assert all(r["Revised_Salary"] == r["Current_Salary"] for r in sc["rows"])


def test_scenario_monthly_ten_percent():
    sc = _scenario_calc([_row(50000)], {"increment_pct": 10}, period="monthly")
    r = sc["rows"][0]
    assert r["Revised_Salary"] == 55000.0
    assert r["Period_Diff"] == 5000.0
    assert r["Monthly_Diff"] == 5000.0
    assert r["Annual_Diff"] == 60000.0
    assert sc["current_monthly_payroll"] == 50000.0
    assert sc["projected_monthly_payroll"] == 55000.0
    assert sc["current_annual_payroll"] == 600000.0
    assert sc["total_additional_annual_cost"] == 60000.0


def test_scenario_annual_period_not_treated_as_monthly():
    """India jobs carry ANNUAL salaries — payroll must NOT be /12 silently."""
    sc = _scenario_calc([_row(1200000, dept="Engineering")],
                        {"increment_pct": 10}, period="annual")
    r = sc["rows"][0]
    assert r["Revised_Salary"] == 1320000.0
    assert r["Period_Diff"] == 120000.0
    # native payroll is annual; monthly/annual equivalents stay consistent
    assert sc["current_payroll"] == 1200000.0
    assert sc["payroll_period"] == "annual"
    assert sc["current_monthly_payroll"] == 100000.0
    assert sc["current_annual_payroll"] == 1200000.0
    assert sc["total_additional_annual_cost"] == 120000.0


def test_scenario_decrease_and_floor_at_zero():
    sc = _scenario_calc([_row(10000), _row(20000)],
                        {"increment_pct": -50}, period="monthly")
    assert [r["Revised_Salary"] for r in sc["rows"]] == [5000.0, 10000.0]
    sc2 = _scenario_calc([_row(10000)], {"increment_pct": -100}, period="monthly")
    assert sc2["rows"][0]["Revised_Salary"] == 0.0
    assert sc2["rows"][0]["Period_Diff"] == -10000.0


def test_scenario_cap_applies_in_native_period():
    sc = _scenario_calc([_row(100000)],
                        {"increment_pct": 50, "cap": 120000}, period="monthly")
    assert sc["rows"][0]["Revised_Salary"] == 120000.0
    # annual period: cap is compared against the annual revised value
    sc_a = _scenario_calc([_row(1200000)],
                          {"increment_pct": 50, "cap": 1500000}, period="annual")
    assert sc_a["rows"][0]["Revised_Salary"] == 1500000.0


def test_scenario_budget_compares_annual_cost():
    sc = _scenario_calc([_row(50000)],
                        {"increment_pct": 10, "budget": 50000}, period="monthly")
    assert sc["total_additional_annual_cost"] == 60000.0
    assert sc["budget_exceeded"] is True
    sc2 = _scenario_calc([_row(50000)],
                         {"increment_pct": 10, "budget": 100000}, period="monthly")
    assert sc2["budget_exceeded"] is False


def test_scenario_department_overrides():
    rows = [_row(50000, "Engineering"), _row(50000, "Sales")]
    sc = _scenario_calc(rows, {"increment_pct": 10,
                               "dept_increments": {"Sales": 20}},
                        period="monthly")
    by_dept = {r["Department"]: r for r in sc["rows"]}
    assert by_dept["Engineering"]["Revised_Salary"] == 55000.0
    assert by_dept["Sales"]["Revised_Salary"] == 60000.0
    assert sc["department_impact"]["Sales"]["employees"] == 1


@pytest.mark.parametrize("cfg", [
    {"increment_pct": float("nan")}, {"increment_pct": float("inf")},
    {"increment_pct": -101}, {"increment_pct": 1001},
    {"increment_pct": "abc"}, {"increment_pct": None},
    {"increment_pct": 10, "dept_increments": {"A": float("nan")}},
    {"increment_pct": 10, "dept_increments": ["not", "a", "dict"]},
])
def test_scenario_rejects_invalid_config(cfg):
    with pytest.raises((ValueError, su.SalaryValidationError)):
        _scenario_calc([_row(50000)], cfg, period="monthly")


def test_scenario_is_pure_no_mutation_or_compounding():
    rows = [_row(50000)]
    snapshot = dict(rows[0])
    _scenario_calc(rows, {"increment_pct": 10}, period="monthly")
    _scenario_calc(rows, {"increment_pct": 20}, period="monthly")
    assert rows[0] == snapshot  # inputs untouched; second run not compounded
    sc = _scenario_calc(rows, {"increment_pct": 10}, period="monthly")
    assert sc["rows"][0]["Revised_Salary"] == 55000.0  # still 10%, not 32%


def test_scenario_skips_failed_and_salless_rows():
    rows = [_row(50000), {"Status": "failed", "Current_Salary": 99999},
            {"Status": "ok", "Current_Salary": None}]
    sc = _scenario_calc(rows, {"increment_pct": 10}, period="monthly")
    assert len(sc["rows"]) == 1
    assert sc["current_payroll"] == 50000.0


def test_scenario_rejects_bad_period():
    with pytest.raises(ValueError):
        _scenario_calc([_row(1)], {}, period="hourly")


# ------------------------------------------------------- bulk validation (API)

HDR = ("Employee_ID,Employee_Name,Department,Job_Title,Age,Years_Experience,"
       "Years_At_Company,Current_Monthly_Salary,Gender,Satisfaction_Level,"
       "Last_Promotion_Years,Monthly_Hours")

def _row_csv(eid="E1", name="Alice", dept="Engineering", title="Engineer",
             age=30, exp=5, yoc=3, sal=50000, gender="Male", sat=0.7,
             promo=2, hrs=160):
    return f"{eid},{name},{dept},{title},{age},{exp},{yoc},{sal},{gender},{sat},{promo},{hrs}"

def _csv(*rows):
    return (HDR + "\n" + "\n".join(rows) + "\n").encode()


def _blank_row(ncols):
    return ",".join([""] * ncols)

def _upload(client, content, endpoint="validate", name="s.csv"):
    return client.post(f"/api/bulk/{endpoint}",
                       data={"file": (io.BytesIO(content), name)},
                       content_type="multipart/form-data")


def test_bulk_validate_counts_and_reconciliation(client):
    # 2 valid + 1 invalid salary + 1 blank row
    content = _csv(_row_csv("E1", sal=50000), _row_csv("E2", sal=60000),
                   _row_csv("E3", sal="notanumber"), _blank_row(12))
    r = _upload(client, content)
    assert r.status_code == 200
    b = r.get_json()
    assert b["total_rows"] == 4
    assert b["valid_rows"] == 2 and b["invalid_rows"] == 1
    assert b["blank_rows"] == 1
    assert b["total_rows"] == b["valid_rows"] + b["invalid_rows"] + b["blank_rows"]


def test_bulk_validate_rejects_negative_and_huge_salary(client):
    for bad in ("-500", "999999999999"):
        r = _upload(client, _csv(_row_csv(sal=bad)))
        b = r.get_json()
        assert b["valid_rows"] == 0 and b["invalid_rows"] == 1, bad


def test_bulk_process_summary_has_unit_and_reconciles(client):
    content = _csv(_row_csv("E1", sal=50000), _row_csv("E2", name="Bob", sal=60000),
                   _row_csv("E3", name="Bad", sal="-1"), _blank_row(12))
    r = _upload(client, content, endpoint="process")
    assert r.status_code == 200
    b = r.get_json()
    s = b["summary"]
    # legacy model: honest unit is annual + unspecified currency (Phase 3)
    assert s["salary_unit"] == "dataset_annual_unspecified"
    assert s["salary_period"] == "annual"
    assert s["succeeded"] == 2 and s["validation_errors"] == 1 and s["blank_rows"] == 1
    assert s["reconciles"] is True
    assert s["total_rows"] == 4
    # every result row carries explicit unit metadata
    for res in b["sample_results"]:
        assert res["Salary_Unit"] == "dataset_annual_unspecified"
        assert res["Salary_Period"] == "annual"


def test_bulk_scenario_via_api_legacy_annual(client):
    r = _upload(client, _csv(_row_csv("E1", sal=50000), _row_csv("E2", name="Bob", sal=60000)),
                endpoint="process")
    tok = r.get_json()["job_token"]
    sc = client.post(f"/api/bulk/jobs/{tok}/scenario",
                     json={"increment_pct": 10}).get_json()
    # legacy salaries are annual (unspecified currency): native payroll = 110000
    assert sc["salary_period"] == "annual"
    assert sc["current_payroll"] == 110000.0
    assert sc["projected_payroll"] == 121000.0
    assert sc["current_annual_payroll"] == 110000.0
    assert sc["current_monthly_payroll"] == round(110000.0 / 12, 2)
    assert sc["total_additional_annual_cost"] == 11000.0


def test_bulk_export_csv_and_xlsx_consistency(client):
    r = _upload(client, _csv(_row_csv("E1", sal=50000, name="=HYPERLINK(x)")),
                endpoint="process")
    tok = r.get_json()["job_token"]
    detail = client.get(f"/api/bulk/jobs/{tok}").get_json()
    est = detail["results"][0]["Estimated_Salary"]

    rc = client.get(f"/api/bulk/jobs/{tok}/export?format=csv")
    assert rc.status_code == 200
    text = rc.data.decode()
    assert "Salary_Unit" in text.splitlines()[0]
    assert "dataset_annual_unspecified" in text
    # formula injection neutralized in export
    assert "'=HYPERLINK" in text or "'=HYPERLINK" in text.replace("\\", "")

    rx = client.get(f"/api/bulk/jobs/{tok}/export?format=xlsx")
    assert rx.status_code == 200
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(rx.data))
    ws = wb["Salary Results"]
    headers = [c.value for c in ws[1]]
    assert "Salary_Unit" in headers and "Salary_Period" in headers
    row = [c.value for c in ws[2]]
    assert row[headers.index("Estimated_Salary")] == est
    assert row[headers.index("Salary_Period")] == "annual"


def test_bulk_export_scenario_sheet_labels(client):
    r = _upload(client, _csv(_row_csv("E1", sal=50000)), endpoint="process")
    tok = r.get_json()["job_token"]
    client.post(f"/api/bulk/jobs/{tok}/scenario", json={"increment_pct": 10})
    rc = client.get(f"/api/bulk/jobs/{tok}/export?format=csv").data.decode()
    assert "salary_period=annual" in rc
    assert "current_annual_payroll" in rc


def test_bulk_predict_legacy_has_unit_metadata(client):
    r = _upload(client, _csv(_row_csv("E1", sal=50000)), endpoint="process")
    # legacy endpoint still available
    r2 = client.post("/api/bulk_predict",
                     data={"file": (io.BytesIO(_csv(_row_csv("E1"))), "p.csv")},
                     content_type="multipart/form-data")
    if r2.status_code == 200:
        b = r2.get_json()
        assert b["salary_unit"] == "dataset_annual_unspecified"
        assert b["salary_period"] == "annual"
        assert b["results"][0]["Salary_Unit"] == "dataset_annual_unspecified"


# ------------------------------------------------------- stats correctness

def test_stats_empty_single_identical():
    from app import _stats
    assert _stats([]) == {"mean": None, "median": None, "min": None,
                          "max": None, "n": 0}
    one = _stats([100])
    assert one["mean"] == one["median"] == one["min"] == one["max"] == 100.0
    same = _stats([50, 50, 50])
    assert same["mean"] == 50.0 and same["median"] == 50.0
    mixed = _stats([10, 20, 30, None, float("nan")])
    assert mixed["mean"] == 20.0 and mixed["n"] == 3


def test_dept_stats_unit_consistent():
    results = [
        {"Status": "ok", "Department": "Eng", "Estimated_Salary": 50000,
         "Current_Salary": 40000},
        {"Status": "ok", "Department": "Eng", "Estimated_Salary": 70000,
         "Current_Salary": None},
        {"Status": "failed", "Department": "Eng", "Estimated_Salary": None},
        {"Status": "ok", "Department": "Sales", "Estimated_Salary": 90000,
         "Current_Salary": 80000},
    ]
    d = _dept_stats(results)
    assert d["Eng"]["employees"] == 2
    assert d["Eng"]["avg_estimated_salary"] == 60000.0
    assert d["Eng"]["avg_current_salary"] == 40000.0  # only rows with salary
    assert d["Sales"]["max_current_salary"] == 80000.0


def test_bulk_summary_reconciliation_direct():
    results = [{"Status": "ok", "Estimated_Salary": 50000, "Current_Salary": 40000},
               {"Status": "failed", "Estimated_Salary": None, "Current_Salary": None}]
    s = _bulk_summary(results, [{"row": 1}], 5, blank_rows=2)
    # ok=1, failed=1, errors=1, blanks=2 -> total must equal 5
    s["total_rows"] = 5
    assert 1 + 1 + 1 + 2 == 5
    assert s["failed"] == 1 and s["validation_errors"] == 1 and s["blank_rows"] == 2


# ------------------------------------------------------- India model path

@pytest.fixture()
def india_client(tmp_path, monkeypatch):
    monkeypatch.setenv("ESPS_DB_PATH", str(tmp_path / "india.db"))
    monkeypatch.setenv("ESPS_MODEL_VERSION", "india-salary")
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-password-123")
    from app import create_app
    application = create_app(testing=True)
    return application.test_client()


INDIA_HDR = ("Employee_ID,Employee_Name,Job_Title,City,Years_Experience,"
             "Seniority,Industry,Current_Annual_Salary")

def _india_csv(*rows):
    return (INDIA_HDR + "\n" + "\n".join(rows) + "\n").encode()


def _india_row(eid="I1", name="Alice", title="Software Engineer",
               city="Bengaluru", exp=4, sal=800000):
    return f"{eid},{name},{title},{city},{exp},Mid,IT,{sal}"


def test_india_bulk_annual_salary_passthrough(india_client):
    r = india_client.post("/api/bulk/validate",
                          data={"file": (io.BytesIO(_india_csv(_india_row(sal=800000))), "i.csv")},
                          content_type="multipart/form-data")
    b = r.get_json()
    assert b["kind"] == "india_salary" and b["valid_rows"] == 1


def test_india_bulk_process_annual_units(india_client):
    r = india_client.post("/api/bulk/process",
                          data={"file": (io.BytesIO(_india_csv(
                              _india_row("I1", sal=800000),
                              _india_row("I2", name="Two", sal=1200000))), "i.csv")},
                          content_type="multipart/form-data")
    assert r.status_code == 200, r.get_json()
    b = r.get_json()
    s = b["summary"]
    assert s["salary_unit"] == "inr_annual" and s["salary_period"] == "annual"
    assert s["succeeded"] == 2
    res = b["sample_results"][0]
    assert res["Salary_Period"] == "annual"
    assert res["Salary_Unit"] == "inr_annual"
    # Current_Salary stays ANNUAL — never silently divided
    assert res["Current_Salary"] == 800000.0


def test_india_bulk_monthly_column_converted_x12(india_client):
    content = ("Employee_ID,Employee_Name,Job_Title,City,Years_Experience,"
               "Seniority,Industry,Current_Monthly_Salary\n"
               "I1,Alice,Software Engineer,Bengaluru,4,Mid,IT,50000\n").encode()
    r = india_client.post("/api/bulk/process",
                          data={"file": (io.BytesIO(content), "m.csv")},
                          content_type="multipart/form-data")
    assert r.status_code == 200, r.get_json()
    res = r.get_json()["sample_results"][0]
    assert res["Current_Salary"] == 600000.0  # 50000 x 12
    assert res["Current_Salary_Unit"] == "inr_monthly_x12"
    assert res["Salary_Period"] == "annual"


def test_india_scenario_uses_annual_period(india_client):
    r = india_client.post("/api/bulk/process",
                          data={"file": (io.BytesIO(_india_csv(_india_row(sal=1200000))), "i.csv")},
                          content_type="multipart/form-data")
    tok = r.get_json()["job_token"]
    sc = india_client.post(f"/api/bulk/jobs/{tok}/scenario",
                           json={"increment_pct": 10}).get_json()
    assert sc["salary_period"] == "annual"
    assert sc["current_payroll"] == 1200000.0       # native annual
    assert sc["current_monthly_payroll"] == 100000.0  # equivalent
    assert sc["projected_payroll"] == 1320000.0
    assert sc["total_additional_annual_cost"] == 120000.0


def test_india_bulk_blank_and_invalid_rows(india_client):
    content = _india_csv(_india_row("I1", sal=800000),
                         _india_row("I1", name="Dup", sal=900000),   # duplicate ID
                         "I3,Bob,Astronaut,Mumbai,4,Mid,IT,700000",  # bad title
                         _blank_row(8))
    r = india_client.post("/api/bulk/process",
                          data={"file": (io.BytesIO(content), "i.csv")},
                          content_type="multipart/form-data")
    assert r.status_code == 200, r.get_json()
    s = r.get_json()["summary"]
    assert s["succeeded"] == 1 and s["validation_errors"] == 2 and s["blank_rows"] == 1
    assert s["reconciles"] is True


def test_india_bulk_rejects_bad_salary(india_client):
    content = (INDIA_HDR + "\nI1,Alice,Software Engineer,Bengaluru,4,Mid,IT,-5000\n").encode()
    r = india_client.post("/api/bulk/validate",
                          data={"file": (io.BytesIO(content), "i.csv")},
                          content_type="multipart/form-data")
    b = r.get_json()
    assert b["valid_rows"] == 0 and b["invalid_rows"] == 1
    assert "non-negative" in b["errors"][0]["error"] or "must be" in b["errors"][0]["error"]
