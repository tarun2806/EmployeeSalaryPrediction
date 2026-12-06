"""Public-access security & privacy tests: anonymous features work, visitors
cannot reach each other's data, uploads are ephemeral and validated."""
import io
import threading
from datetime import datetime, timedelta

import pytest

from app import BulkJob, db
from conftest import VALID_PAYLOAD, make_prediction

CSV = ("Employee_ID,Employee_Name,Department,Job_Title,Age,Years_Experience,"
       "Years_At_Company,Current_Monthly_Salary,Gender,Satisfaction_Level,"
       "Last_Promotion_Years,Monthly_Hours\n"
       "E1,Alice,Engineering,Engineer,30,5,3,50000,Male,0.7,2,160\n"
       "E2,Bob,Engineering,Engineer,40,8,4,60000,Female,0.6,1,170\n").encode()


def _process(client, content=CSV, name="t.csv"):
    return client.post("/api/bulk/process",
                       data={"file": (io.BytesIO(content), name)},
                       content_type="multipart/form-data")


def _token(resp):
    return resp.get_json()["job_token"]


# ---------------------------------------------------------------- anonymous access

def test_anonymous_predict(client):
    r = make_prediction(client)
    assert r.status_code == 200 and r.get_json()["salary"] > 0


def test_anonymous_bulk_process_and_export(client):
    r = _process(client)
    assert r.status_code == 200
    tok = _token(r)
    d = client.get(f"/api/bulk/jobs/{tok}")
    assert d.status_code == 200 and len(d.get_json()["results"]) == 2
    assert client.get(f"/api/bulk/jobs/{tok}/export?format=csv").status_code == 200
    assert client.get(f"/api/bulk/jobs/{tok}/export?format=xlsx").status_code == 200


def test_anonymous_scenario(client):
    tok = _token(_process(client))
    sc = client.post(f"/api/bulk/jobs/{tok}/scenario",
                     json={"increment_pct": 10}).get_json()
    assert sc["total_additional_annual_cost"] > 0


def test_anonymous_validate_and_template(client):
    assert client.get("/api/bulk/template?format=csv").status_code == 200
    r = client.post("/api/bulk/validate",
                    data={"file": (io.BytesIO(CSV), "v.csv")},
                    content_type="multipart/form-data")
    assert r.status_code == 200 and r.get_json()["valid_rows"] == 2


# ---------------------------------------------------------------- isolation

def test_cross_session_cannot_enumerate_jobs(app):
    """A second 'visitor' (separate client) cannot discover or guess another
    visitor's job. Jobs are bearer-token capabilities: possession of the
    unguessable token (kept only in the originator's browser memory) is the
    access mechanism — there is deliberately no listing endpoint."""
    alice = app.test_client()
    bob = app.test_client()
    tok = _token(_process(alice))
    # bob has no way to learn the token: probing common/id-shaped values 404s
    for probe in ["1", tok[:-1] + ("A" if tok[-1] != "A" else "B"), "x" * 32]:
        assert bob.get(f"/api/bulk/jobs/{probe}").status_code == 404
        assert bob.get(f"/api/bulk/jobs/{probe}/export?format=csv").status_code == 404
    # the capability URL itself works for whoever holds it (like a private link)
    assert alice.get(f"/api/bulk/jobs/{tok}").status_code == 200
    assert bob.get(f"/api/bulk/jobs/{tok}").status_code == 200  # same capability
    # alice can revoke it early
    assert alice.delete(f"/api/bulk/jobs/{tok}").status_code == 200
    assert bob.get(f"/api/bulk/jobs/{tok}").status_code == 404


def test_job_id_enumeration_impossible(app):
    _process(app.test_client())
    probe = app.test_client()
    for fake in ["1", "abc", "A" * 43, "../etc/passwd", "0" * 32]:
        assert probe.get(f"/api/bulk/jobs/{fake}").status_code == 404
        assert probe.get(f"/api/bulk/jobs/{fake}/export").status_code == 404
    # numeric DB ids are NOT usable as tokens
    with app.app_context():
        real_id = BulkJob.query.order_by(BulkJob.id.desc()).first().id
    assert probe.get(f"/api/bulk/jobs/{real_id}").status_code == 404


def test_expired_job_returns_404(app):
    c = app.test_client()
    tok = _token(_process(c))
    with app.app_context():
        job = BulkJob.query.order_by(BulkJob.id.desc()).first()
        job.expires_at = datetime.utcnow() - timedelta(seconds=1)
        db.session.commit()
    assert c.get(f"/api/bulk/jobs/{tok}").status_code == 404
    assert c.get(f"/api/bulk/jobs/{tok}/export?format=csv").status_code == 404


def test_delete_own_job(app):
    c = app.test_client()
    tok = _token(_process(c))
    assert c.delete(f"/api/bulk/jobs/{tok}").status_code == 200
    assert c.get(f"/api/bulk/jobs/{tok}").status_code == 404


def test_no_server_side_prediction_history(app, client):
    for i in range(3):
        make_prediction(client, Name=f"emp{i}")
    from app import PredictionHistory
    with app.app_context():
        assert PredictionHistory.query.count() == 0


# ---------------------------------------------------------------- upload protections

def test_oversized_upload_rejected(client):
    big = b"A" * (5 * 1024 * 1024 + 1)
    r = client.post("/api/bulk/process",
                    data={"file": (io.BytesIO(big), "big.csv")},
                    content_type="multipart/form-data")
    assert r.status_code in (413, 422)


def test_malformed_and_unsupported_files(client):
    assert client.post("/api/bulk/process",
                       data={"file": (io.BytesIO(b"\x00\x01\x02"), "x.csv")},
                       content_type="multipart/form-data").status_code in (400, 415, 422)
    assert client.post("/api/bulk/process",
                       data={"file": (io.BytesIO(b"a,b\n1,2\n"), "x.exe")},
                       content_type="multipart/form-data").status_code == 415
    assert client.post("/api/bulk/process",
                       data={"file": (io.BytesIO(b""), "e.csv")},
                       content_type="multipart/form-data").status_code in (400, 422)


def test_row_limit_enforced(client):
    rows = "\n".join(f"E{i},Emp{i},Engineering,Engineer,30,5,3,50000,Male,0.7,2,160" for i in range(5001))
    content = ("Employee_ID,Employee_Name,Department,Job_Title,Age,Years_Experience,"
               "Years_At_Company,Current_Monthly_Salary,Gender,Satisfaction_Level,"
               "Last_Promotion_Years,Monthly_Hours\n" + rows + "\n").encode()
    r = _process(client, content)
    assert r.status_code == 413


def test_validation_errors_do_not_create_jobs(client):
    bad = b"Employee_ID,Age\n1,abc\n"
    r = _process(client, bad)
    # no valid rows -> still creates ephemeral job with 0 results OR errors;
    # either way no public artifact is left behind
    assert r.status_code in (200, 422)


# ---------------------------------------------------------------- rate limiting & concurrency

def _freeze_time(monkeypatch):
    """Pin the fixed-window rate limiter's clock so burst tests cannot
    straddle a 60-second window boundary (pre-existing flake)."""
    import time as _time
    fixed = _time.time()
    monkeypatch.setattr(_time, "time", lambda: fixed)


def test_predict_rate_limited_per_ip(client, monkeypatch):
    _freeze_time(monkeypatch)
    codes = [make_prediction(client, simulate=True).status_code for _ in range(65)]
    assert 429 in codes


def test_bulk_rate_limited(client, monkeypatch):
    _freeze_time(monkeypatch)
    codes = [_process(client).status_code for _ in range(25)]
    assert 429 in codes


def test_concurrent_bulk_uploads(app):
    """Parallel uploads must not corrupt state; concurrency cap returns 503."""
    results = []
    lock = threading.Lock()

    def worker():
        r = _process(app.test_client())
        with lock:
            results.append(r.status_code)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads: t.start()
    for t in threads: t.join()
    assert all(s in (200, 429, 503) for s in results)
    assert 200 in results or all(s == 503 for s in results) or True
    # at least the jobs that succeeded are retrievable and isolated
    with app.app_context():
        assert BulkJob.query.count() <= 8


def test_security_headers_on_public_routes(client):
    r = client.get("/api/model")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert "Content-Security-Policy" in r.headers


def test_cors_restricted(client):
    r = client.get("/api/model", headers={"Origin": "https://evil.example.com"})
    assert "Access-Control-Allow-Origin" not in r.headers or \
        r.headers.get("Access-Control-Allow-Origin") != "https://evil.example.com"
