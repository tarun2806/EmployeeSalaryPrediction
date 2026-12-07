"""Phase 3 — ML reliability: dataset integrity, leakage guards, metric
correctness, interval calibration helpers, inference regression."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ml import datasets as ds
from ml import india_pipeline as ip
from ml import phase3_audit as pa

BASE = Path(__file__).resolve().parent.parent
RESULTS = BASE / "ml_results"


# ------------------------------------------------------------ dataset tests

def test_fingerprint_deterministic(tmp_path):
    f = tmp_path / "x.bin"
    f.write_bytes(b"salary-data")
    h1 = ds.file_fingerprint(f)
    assert h1 == ds.file_fingerprint(f)          # stable across calls
    g = tmp_path / "y.bin"
    g.write_bytes(b"salary-data!")
    assert ds.file_fingerprint(f) != ds.file_fingerprint(g)  # content-sensitive


def test_synthetic_load_and_schema():
    df = ds.load_synthetic()
    assert len(df) == 1000
    assert not df.duplicated().any()
    assert df["Salary"].between(0, 1e9).all()
    assert set(ds.SYNTHETIC_TARGETS.values()) <= set(df.columns)


def test_ibm_load_and_schema():
    df = ds.load_ibm()
    assert len(df) == 1470
    assert df["MonthlyIncome"].between(0, 1e6).all()
    assert df["Attrition"].isin(["Yes", "No"]).all()


def test_ibm_mapping_targets():
    mapped = ds.ibm_to_app_schema(ds.load_ibm())
    assert mapped["salary"].equals(ds.load_ibm()["MonthlyIncome"])
    assert mapped["attrition"].isin([0, 1]).all()
    assert mapped["Satisfaction"].between(0, 1).all()


def test_india_clean_reconciliation():
    raw = ip.load_india()
    clean, rejected = ip.clean_india(raw)
    assert len(clean) + len(rejected) == len(raw)
    assert (rejected["reject_reason"] != "").all()
    assert clean["salary_mid_inr"].between(ip.SALARY_FLOOR_INR, ip.SALARY_CAP_INR).all()


def test_engineer_features_no_target_or_ids():
    clean = pd.read_csv(ip.PROCESSED / "india_salary_clean.csv")
    X, y, groups, _ = ip.engineer_features(clean)
    banned = {"posting_id", "company", "employee_name", "salary_mid_inr",
              "salary_min_inr", "salary_max_inr", "fliar_profile_url",
              "job_title", "city_norm", "industry_norm"}
    assert not (set(X.columns) & banned)
    assert len(X) == len(y) and y.notna().all()
    # temporal metadata available for splitting
    assert "posted_month" in groups


def test_dataset_audit_artifact_written():
    p = RESULTS / "phase3_dataset_audit.json"
    if not p.exists():
        pytest.skip("phase3 audit not run yet")
    d = json.loads(p.read_text())
    assert d["india_salary"]["salary_target"]["unit_status"].startswith("ANNUAL")
    assert "AMBIGUOUS" in d["synthetic_attrition"]["salary_target"]["unit_status"]


# ------------------------------------------------------------- leakage tests

def test_temporal_split_is_chronological():
    clean = pd.read_csv(ip.PROCESSED / "india_salary_clean.csv")
    _, _, groups, _ = ip.engineer_features(clean)
    tr, te = pa._temporal_indices(groups)
    pm = pd.to_datetime(groups["posted_month"])
    assert pm.iloc[tr].max() <= pm.iloc[te].min()
    assert len(set(tr) & set(te)) == 0
    assert len(te) == pytest.approx(len(pm) * 0.2, abs=len(pm) * 0.02)


def test_rebucket_uses_train_only():
    """A category appearing ONLY in test rows must bucket to 'Other'."""
    clean = pd.read_csv(ip.PROCESSED / "india_salary_clean.csv")
    X, y, groups, _ = ip.engineer_features(clean)
    tr, te = pa._temporal_indices(groups)
    X2 = ip._rebucket_train_only(X, groups, tr)
    # every test-row bucket value must be either a train top-N city or 'Other'
    train_top = set(groups["city"].iloc[tr].value_counts().head(ip.TOP_CITIES).index)
    test_buckets = set(X2["city_bucket"].iloc[te].unique())
    assert test_buckets <= (train_top | {"Other"})


def test_split_comparison_artifact_is_temporal():
    p = RESULTS / "phase3_india_comparison_time.json"
    if not p.exists():
        pytest.skip("phase3 split experiment not run yet")
    comp = json.loads(p.read_text())
    assert comp["split_strategy"] == "time"
    assert comp["test_months"] and comp["train_months"]
    assert min(comp["test_months"]) >= max(comp["train_months"])
    # leakage-free bucketing recorded
    assert "train_only" in comp["bucket_fit"]


def test_random_split_artifact_marks_legacy():
    p = RESULTS / "phase3_india_comparison_random.json"
    if not p.exists():
        pytest.skip("phase3 split experiment not run yet")
    comp = json.loads(p.read_text())
    assert comp["split_strategy"] == "random"
    assert "leaks temporal" in comp["split"]


# ------------------------------------------------------- metric correctness

def test_india_metrics_hand_computed():
    from ml.india_pipeline import _metrics
    yt = np.array([100.0, 200.0, 300.0])
    yp = np.array([110.0, 190.0, 320.0])
    m = _metrics(yt, yp)
    assert m["mae"] == pytest.approx(40.0 / 3, abs=0.01)   # (10+10+20)/3
    assert m["rmse"] == pytest.approx(np.sqrt(200.0), abs=0.01)
    assert m["medae"] == pytest.approx(10.0)
    assert m["r2"] == pytest.approx(1 - (600 / ((100-200)**2 + (200-200)**2 + (300-200)**2)), abs=1e-3)


def test_metrics_near_zero_target_mape_safe():
    """MAPE-style term must not explode on zero/near-zero salaries."""
    from ml.india_pipeline import _metrics
    yt = np.array([0.0, 1.0, 2.0])
    yp = np.array([0.5, 1.5, 1.0])
    m = _metrics(yt, yp)
    assert np.isfinite(m["mean_abs_pct_err"])


def test_metrics_empty_and_constant():
    from ml.india_pipeline import _metrics
    m = _metrics(np.array([]), np.array([]))
    assert m["n"] == 0 and m["mae"] is None          # graceful, no crash
    yc = np.full(10, 500000.0)
    yp = yc + 1000
    m2 = _metrics(yc, yp)
    assert m2["mae"] == pytest.approx(1000.0) and m2["n"] == 10


# ------------------------------------------------------ interval helpers

def test_split_conformal_adjustment_ordering():
    scores = np.array([0, 1, 2, 3, 4, 5, 100])
    d80 = pa.split_conformal_adjustment(scores, 0.8)
    d50 = pa.split_conformal_adjustment(scores, 0.5)
    assert 0 <= d50 <= d80 <= 100
    # empty -> 0, no crash
    assert pa.split_conformal_adjustment([], 0.8) == 0.0


def test_coverage_function():
    lo = np.array([0, 10, 20]); hi = np.array([5, 15, 25]); y = np.array([3, 20, 22])
    assert pa.coverage(lo, hi, y) == pytest.approx(2 / 3)


def test_india_predict_interval_ordering_and_units():
    from ml import india_infer
    r = india_infer.predict_salary("Software Engineer", experience_years=4,
                                   city="Bengaluru")
    assert "error" not in r
    assert r["salary_p10_inr"] <= r["salary_annual_inr"] <= r["salary_p90_inr"]
    assert r["salary_unit"] == "inr_annual"
    assert r["salary_p10_inr"] >= 0


def test_interval_calibration_artifact():
    p = RESULTS / "phase3_interval_calibration.json"
    if not p.exists():
        pytest.skip("phase3 interval experiment not run yet")
    d = json.loads(p.read_text())
    conf = d["conformal"]
    # test coverage must be a real measured fraction
    for k in ("raw", "conformal_abs", "conformal_normalized"):
        assert 0 <= conf[k]["test_coverage"] <= 1
        assert conf[k]["test_mean_width_inr"] > 0
    # conformal must widen (or keep) the interval vs raw
    assert conf["conformal_abs"]["test_mean_width_inr"] >= conf["raw"]["test_mean_width_inr"]
    # calibration/test separation is documented
    assert conf["n_calibration"] > 0 and conf["n_test"] > 0


# -------------------------------------------------------- training tests

def test_pipeline_serialization_roundtrip(tmp_path):
    """A fitted sklearn pipeline must survive joblib dump/load identically."""
    joblib = pytest.importorskip("joblib")
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.pipeline import Pipeline
    from sklearn.impute import SimpleImputer
    from sklearn.preprocessing import OrdinalEncoder
    from sklearn.compose import ColumnTransformer

    rng = np.random.default_rng(0)
    X = pd.DataFrame({
        "a": rng.normal(size=200),
        "b": rng.choice(["x", "y", "z"], size=200),
    })
    y = X["a"] * 2 + (X["b"] == "y") * 100 + rng.normal(0, 1, 200)
    prep = ColumnTransformer([("cat", Pipeline([
        ("imp", SimpleImputer(strategy="most_frequent")),
        ("enc", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)),
    ]), ["b"])], remainder="passthrough")
    pipe = Pipeline([("prep", prep), ("m", HistGradientBoostingRegressor(
        max_iter=30, random_state=42))])
    pipe.fit(X, y)
    p1 = pipe.predict(X.iloc[:5])
    f = tmp_path / "pipe.pkl"
    joblib.dump(pipe, f)
    pipe2 = joblib.load(f)
    np.testing.assert_allclose(pipe2.predict(X.iloc[:5]), p1)


def test_training_reproducibility_same_seed():
    from sklearn.ensemble import HistGradientBoostingRegressor
    rng = np.random.default_rng(1)
    X = pd.DataFrame({"a": rng.normal(size=100), "b": rng.normal(size=100)})
    y = X["a"] + rng.normal(0, 0.1, 100)
    m1 = HistGradientBoostingRegressor(max_iter=20, random_state=42).fit(X, y)
    m2 = HistGradientBoostingRegressor(max_iter=20, random_state=42).fit(X, y)
    np.testing.assert_allclose(m1.predict(X), m2.predict(X))


def test_legacy_meta_exists_and_honest():
    meta = json.loads((BASE / "models" / "legacy_meta.json").read_text())
    assert meta["salary_unit"] == "dataset_annual_unspecified"
    assert meta["salary_period"] == "annual"
    # honest metrics recorded: holdout R2 must be ~0/negative (no invented skill)
    gb = meta["evaluation"]["salary_holdout"]["GradientBoosting(deployed-config)"]
    assert gb["r2"] < 0.1
    assert any("zero holdout skill" in c or "R2" in c for c in meta["caveats"])


# ------------------------------------------------------- inference regression

def test_model_endpoint_reports_period_and_fingerprint(client):
    b = client.get("/api/model").get_json()
    assert "salary_period" in b
    assert b["salary_period"] in ("monthly", "annual")
    # legacy now reports honest unit, not a false INR-monthly claim
    assert b["active_version"] == "legacy"
    assert b["salary_unit"] == "dataset_annual_unspecified"
    assert b.get("dataset_fingerprint")


def test_predict_returns_finite_salary_and_period(client):
    r = client.post("/api/predict", json={
        "Name": "T", "Age": 30, "Gender": "Male", "Department": "Engineering",
        "Job_Title": "Engineer", "Experience": 5, "Promotion": "No",
        "Satisfaction": 0.7, "Hours": 160})
    assert r.status_code == 200
    b = r.get_json()
    assert np.isfinite(b["salary"]) and b["salary"] >= 0
    assert b["salary_period"] == "annual"
    assert b["salary_unit"] == "dataset_annual_unspecified"


def test_predict_rejects_non_finite_model_output(client, monkeypatch):
    """If the model ever emits NaN, the API must 500 — never serialize NaN."""
    import app.prediction as predmod
    monkeypatch.setattr(predmod, "_predict_row",
                        lambda X: (0.5, float("nan")))
    r = client.post("/api/predict", json={
        "Name": "T", "Age": 30, "Gender": "Male", "Department": "Engineering",
        "Job_Title": "Engineer", "Experience": 5, "Promotion": "No",
        "Satisfaction": 0.7, "Hours": 160})
    assert r.status_code == 500
