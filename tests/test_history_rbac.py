"""History privacy: no server-side shared history exists. Predictions are
anonymous and persist nothing server-side; history lives in the browser."""
import io

from conftest import VALID_PAYLOAD, count_history, make_prediction


def test_predict_is_anonymous_and_stateless(client, app):
    before = count_history(app)
    r = make_prediction(client)
    assert r.status_code == 200
    assert count_history(app) == before  # nothing persisted server-side


def test_predict_does_not_store_name_or_pii(client, app):
    r = make_prediction(client, Name="<script>alert(1)</script>")
    assert r.status_code == 200
    # response contains no record id / server-side handle
    assert "id" not in r.get_json()


def test_history_endpoints_removed(client):
    assert client.get("/api/history").status_code == 404
    assert client.delete("/api/history").status_code == 404
    assert client.delete("/api/history/1").status_code == 404


def test_analytics_reports_no_server_history(client):
    make_prediction(client)
    b = client.get("/api/analytics/summary").get_json()
    assert b["total_predictions"] == 0


def test_bulk_process_leaves_no_public_listing(client, app):
    csv_data = ("Employee_ID,Age,Gender,Department,Job_Title,Years_at_Company,"
                "Satisfaction_Level,Average_Monthly_Hours,Promotion_Last_5Years\n"
                "1,30,Male,Engineering,Engineer,5,0.7,160,0\n").encode()
    r = client.post("/api/bulk/process",
                    data={"file": (io.BytesIO(csv_data), "t.csv")},
                    content_type="multipart/form-data")
    assert r.status_code == 200
    assert client.get("/api/bulk/jobs").status_code == 404  # no enumeration


def test_frontend_safe_dom():
    src = open("static/script.js").read()
    assert "${row.name}" not in src
    for line in src.splitlines():
        if "innerHTML" in line:
            assert 'innerHTML = ""' in line, f"unsafe innerHTML: {line}"


def test_local_history_module_present():
    src = open("static/history.js").read()
    assert "indexedDB" in src and "LocalHistory" in src
