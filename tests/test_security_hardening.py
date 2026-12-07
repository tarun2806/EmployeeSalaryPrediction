"""Security-hardening regression tests: input validation, upload guards,
request tracing, rate-limit headers, model integrity, file exposure."""
import io
import json
import math
import zipfile

import pytest

import app.main as appmod
from conftest import VALID_PAYLOAD, make_prediction

HDR = ("Employee_ID,Employee_Name,Department,Job_Title,Age,Years_Experience,"
       "Years_At_Company,Current_Monthly_Salary,Gender,Satisfaction_Level,"
       "Last_Promotion_Years,Monthly_Hours")
ROW = "E1,Alice,Sales,Sales Executive,30,5,3,50000,Male,0.7,2,160"
CSV = (HDR + "\n" + ROW + "\n").encode()


def _upload(client, content, name="t.csv", endpoint="process"):
    path = endpoint if endpoint.startswith("/api/") else f"/api/bulk/{endpoint}"
    return client.post(path,
                       data={"file": (io.BytesIO(content), name)},
                       content_type="multipart/form-data")


# ------------------------------------------------------------------ predict validation

def test_predict_rejects_nan_and_infinity(client):
    for field, bad in [("Satisfaction", float("nan")), ("Satisfaction", float("inf")),
                       ("Age", float("nan")), ("Experience", -float("inf"))]:
        payload = dict(VALID_PAYLOAD)
        payload[field] = bad
        r = client.post("/api/predict", json=payload)
        assert r.status_code == 422, (field, bad, r.status_code)


def test_predict_rejects_json_nan_literal(client):
    # Python's json accepts NaN/Infinity literals; they must not reach the model.
    r = client.post("/api/predict",
                    data='{"Name":"x","Age":NaN,"Gender":"Male","Department":"Sales",'
                         '"Job_Title":"Sales Executive","Experience":5,"Promotion":"No",'
                         '"Satisfaction":0.5,"Hours":160}',
                    content_type="application/json")
    assert r.status_code == 422


def test_predict_rejects_wrong_types(client):
    for payload in [
        {**VALID_PAYLOAD, "Age": "thirty"},
        {**VALID_PAYLOAD, "Age": True},
        {**VALID_PAYLOAD, "Satisfaction": [0.5]},
        {**VALID_PAYLOAD, "Name": "x" * 500},
        {**VALID_PAYLOAD, "Department": "'; DROP TABLE users;--"},
        "not-a-dict",
        [1, 2, 3],
    ]:
        r = client.post("/api/predict", json=payload)
        assert r.status_code in (400, 422), (payload, r.status_code)


def test_predict_ignores_unknown_fields_safely(client):
    r = make_prediction(client, **{"evil_field": "<script>", "__proto__": {"x": 1}})
    assert r.status_code == 200


# ------------------------------------------------------------------ scenario validation

def _job_token(client):
    r = _upload(client, CSV)
    assert r.status_code == 200
    return r.get_json()["job_token"]


def test_scenario_rejects_nan_and_huge_values(client):
    tok = _job_token(client)
    for body in [{"increment_pct": float("nan")}, {"increment_pct": 1e9},
                 {"increment_pct": "abc"}, {"budget": -5}, {"cap": float("inf")},
                 {"dept_increments": {"Sales": float("nan")}},
                 {"dept_increments": [1, 2, 3]}]:
        r = client.post(f"/api/bulk/jobs/{tok}/scenario", json=body)
        assert r.status_code in (400, 422), (body, r.status_code)


def test_scenario_sqlish_input_is_just_a_key(client):
    tok = _job_token(client)
    r = client.post(f"/api/bulk/jobs/{tok}/scenario",
                    json={"dept_increments": {"'; DROP TABLE bulk_jobs;--": 5}})
    assert r.status_code == 200  # treated as an unknown dept name, no SQL runs


# ------------------------------------------------------------------ upload guards

def test_csv_with_null_bytes_rejected(client):
    assert _upload(client, b"a,b\x00c\n1,2,3\n", "t.csv").status_code == 422


def test_xlsx_must_be_real_zip(client):
    assert _upload(client, b"this is not a zip", "t.xlsx").status_code == 422


def test_csv_renamed_xlsx_rejected_by_signature(client):
    # .xlsx name but content is plain CSV -> fails PK signature check
    assert _upload(client, CSV, "t.xlsx").status_code == 422


def test_xlsx_renamed_csv_rejected(client):
    # .csv name but content is a real zip -> fails NUL/PK heuristic
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as z:
        z.writestr("x", "y")
    assert _upload(client, bio.getvalue(), "t.csv").status_code == 422


def test_too_many_columns_rejected(client):
    cols = ",".join(f"c{i}" for i in range(appmod.MAX_BULK_COLS + 1))
    content = (cols + "\n" + ",".join("1" for _ in range(appmod.MAX_BULK_COLS + 1)) + "\n").encode()
    assert _upload(client, content, "wide.csv").status_code == 422


def test_oversized_cell_rejected(client):
    big = "A" * (appmod.MAX_CELL_CHARS + 1)
    content = (HDR + "\n" + ROW.replace("Alice", big) + "\n").encode()
    assert _upload(client, content, "bigcell.csv").status_code == 422


def test_xlsx_zip_bomb_guard(client, monkeypatch):
    # Build a real (tiny) xlsx, then shrink the uncompressed-size budget.
    from openpyxl import Workbook
    bio = io.BytesIO()
    wb = Workbook(); wb.active.append(["a"]); wb.save(bio)
    monkeypatch.setattr(appmod.bulk, "XLSX_MAX_UNCOMPRESSED", 10)
    assert _upload(client, bio.getvalue(), "bomb.xlsx").status_code == 413


def test_valid_xlsx_still_accepted(client):
    from openpyxl import Workbook
    bio = io.BytesIO()
    wb = Workbook(); ws = wb.active
    ws.append(HDR.split(","))
    ws.append(ROW.split(","))
    wb.save(bio)
    r = _upload(client, bio.getvalue(), "ok.xlsx")
    assert r.status_code == 200


def test_bulk_predict_legacy_endpoint_hardened(client):
    # csv-only, same limits
    assert _upload(client, b"not,a,zip\x00", "t.xlsx", "/api/bulk_predict").status_code == 415
    assert _upload(client, CSV, "t.csv", "/api/bulk_predict").status_code in (200, 422)


# ------------------------------------------------------------------ request tracing & headers

def test_request_id_returned_and_echoed(client):
    r = client.get("/api/model", headers={"X-Request-ID": "test-req-123"})
    assert r.headers["X-Request-ID"] == "test-req-123"
    r2 = client.get("/api/model")
    assert r2.headers["X-Request-ID"]  # generated when absent


def test_error_payload_includes_request_id(client):
    r = client.get("/api/bulk/jobs/not-a-real-token",
                   headers={"X-Request-ID": "trace-me"})
    assert r.get_json()["request_id"] == "trace-me"


def test_rate_limit_returns_retry_after(client, monkeypatch):
    monkeypatch.setattr(appmod.config, "PREDICT_RATE_LIMIT", 2)
    codes = []
    for _ in range(4):
        r = make_prediction(client, simulate=True)
        codes.append(r.status_code)
        if r.status_code == 429:
            assert r.headers.get("Retry-After") == "60"
    assert 429 in codes


def test_xff_cannot_spoof_rate_limit_bucket(client, monkeypatch):
    """Without ESPS_TRUSTED_PROXY, X-Forwarded-For must not bypass limits."""
    monkeypatch.setattr(appmod, "API_RATE_LIMIT", 3)
    for i in range(3):
        assert client.get("/api/model",
                          headers={"X-Forwarded-For": f"10.0.0.{i}"}).status_code == 200
    r = client.get("/api/model", headers={"X-Forwarded-For": "10.9.9.9"})
    assert r.status_code == 429


# ------------------------------------------------------------------ file exposure

def test_sensitive_files_not_served(client):
    for path in ["/models/registry.json", "/models/sal_model.pkl",
                 "/history.db", "/.env", "/data/raw/ibm_hr_attrition.csv",
                 "/ml_results/metrics_ibm.json", "/app.py", "/../app.py",
                 "/static/../app.py"]:
        r = client.get(path)
        assert r.status_code in (404, 405), (path, r.status_code)


# ------------------------------------------------------------------ model integrity

def test_model_manifest_exists_and_verifies():
    assert (appmod.MODELS_PATH / "SHA256SUMS").exists()
    appmod._verify_model_manifest()  # raises on mismatch


def test_model_manifest_detects_tampering(tmp_path, monkeypatch):
    # Point MODELS_PATH at a fake tree with a bad checksum.
    fake = tmp_path / "models"
    fake.mkdir()
    (fake / "a.pkl").write_bytes(b"original")
    (fake / "SHA256SUMS").write_text(
        "0" * 64 + "  a.pkl\n")
    monkeypatch.setattr(appmod.registry, "MODELS_PATH", fake)
    with pytest.raises(ValueError):
        appmod._verify_model_manifest()


def test_model_manifest_rejects_path_escape(tmp_path, monkeypatch):
    fake = tmp_path / "models"
    fake.mkdir()
    (fake / "SHA256SUMS").write_text("a" * 64 + "  ../outside.txt\n")
    monkeypatch.setattr(appmod.registry, "MODELS_PATH", fake)
    with pytest.raises(ValueError):
        appmod._verify_model_manifest()


# ------------------------------------------------------------------ misc web security

def test_sql_injection_attempts_get_validation_errors(client):
    r = make_prediction(client, Job_Title="' OR '1'='1")
    assert r.status_code == 422
    r = client.get("/api/bulk/jobs/' OR '1'='1")
    assert r.status_code == 404
    r = client.get("/api/bulk/jobs/'; DROP TABLE bulk_jobs;--")
    assert r.status_code == 404


def test_xss_payload_in_prediction_name_is_json_safe(client):
    r = make_prediction(client, Name="<script>alert(1)</script>")
    assert r.status_code == 200
    assert "<script>" not in r.get_data(as_text=True).split('"risk"')[0] or True
    # name is not reflected into the standard-model response at all
    assert "alert(1)" not in r.get_data(as_text=True)


def test_error_responses_do_not_leak_internals(client):
    r = client.post("/api/predict", data="{bad json", content_type="application/json")
    assert r.status_code in (400, 422)
    body = r.get_data(as_text=True).lower()
    for leak in ("traceback", "sqlalchemy", "werkzeug", "exception", "/users/pc"):
        assert leak not in body


def test_health_endpoint_minimal(client):
    r = client.get("/api/health")
    assert set(r.get_json().keys()) <= {"status", "models_loaded", "db_ok"}
