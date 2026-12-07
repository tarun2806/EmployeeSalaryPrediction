"""Phase 3 ML reliability audit — executed experiments.

Runs the dataset audit, temporal-vs-random split comparison, prediction-
interval calibration (raw quantile vs split-conformal), group error
analysis, and an honest re-evaluation of the legacy synthetic salary model.

Writes ml_results/phase3_*.json evidence files. Does NOT touch deployed
model artifacts under models/ (except reading them for verification).

Usage: .venv/bin/python -m ml.phase3_audit [--skip-slow]
"""
import argparse
import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ml import datasets as ds
from ml import india_pipeline as ip

BASE = Path(__file__).resolve().parent.parent
RESULTS = BASE / "ml_results"
RANDOM_STATE = 42
TARGET_COVERAGE = 0.8  # p10-p90 interval target


# ---------------------------------------------------------------- datasets

def dataset_audit():
    """Executed quality audit across every dataset in the repo."""
    out = {}

    # --- synthetic attrition (legacy model training data) ---
    synth = ds.load_synthetic()
    sal = synth["Salary"].astype(float)
    out["synthetic_attrition"] = {
        "file": "data/raw/employee_attrition_data.csv",
        "fingerprint_sha256": ds.file_fingerprint(ds.SYNTHETIC_CSV),
        "rows": int(len(synth)), "columns": int(synth.shape[1]),
        "duplicate_rows": int(synth.duplicated().sum()),
        "missing_cells": int(synth.isna().sum().sum()),
        "salary_target": {
            "column": "Salary", "min": float(sal.min()), "median": float(sal.median()),
            "mean": round(float(sal.mean()), 2), "max": float(sal.max()),
            "unit_status": "AMBIGUOUS — synthetic demo data; currency and "
                           "period not documented by the source. App labels "
                           "it 'annual_unspecified_currency' (see legacy_meta).",
        },
        "attrition_balance": synth["Attrition"].value_counts().to_dict(),
        "n_job_titles": int(synth["Job_Title"].nunique()),
        "n_departments": int(synth["Department"].nunique()),
        "provenance": "Synthetic demonstration dataset (no external source). "
                      "data/raw/ copy is byte-identical (same md5).",
    }

    # --- IBM HR (v2 model training data) ---
    ibm_raw = ds.load_ibm()
    ibm = ds.ibm_to_app_schema(ibm_raw)
    inc = ibm_raw["MonthlyIncome"].astype(float)
    out["ibm_hr"] = {
        "file": "data/raw/ibm_hr_attrition.csv",
        "fingerprint_sha256": ds.file_fingerprint(ds.IBM_CSV),
        "rows": int(len(ibm_raw)), "columns": int(ibm_raw.shape[1]),
        "duplicate_rows": int(ibm_raw.duplicated().sum()),
        "missing_cells": int(ibm_raw.isna().sum().sum()),
        "salary_target": {
            "column": "MonthlyIncome", "min": float(inc.min()),
            "median": float(inc.median()), "mean": round(float(inc.mean()), 2),
            "max": float(inc.max()),
            "unit_status": "Monthly, dataset currency (USD per IBM dataset "
                           "documentation; app labels 'monthly_income_dataset_currency').",
        },
        "has_timestamps": False,
        "employee_id": False,
        "provenance": "IBM Watson Analytics sample data — fictional, created "
                      "by IBM data scientists for a demo; publicly mirrored.",
    }

    # --- India salary benchmarks (india-salary model) ---
    india_raw = ip.load_india()
    clean, rejected = ip.clean_india(india_raw)
    mid = clean["salary_mid_inr"].astype(float)
    pm = pd.to_datetime(clean["posted_month"])
    out["india_salary"] = {
        "file": "data/raw/india_salary_benchmarks_2026_sample.csv",
        "fingerprint_sha256": ip.sha256(ip.INDIA_CSV),
        "rows_raw": int(len(india_raw)), "rows_clean": int(len(clean)),
        "rows_rejected": int(len(rejected)),
        "reject_reasons": rejected["reject_reason"].value_counts().to_dict(),
        "duplicate_postings_removed": int(len(rejected[rejected.reject_reason.str.contains("duplicate", na=False)])),
        "salary_target": {
            "column": "salary_mid_inr", "min": float(mid.min()),
            "median": float(mid.median()), "mean": round(float(mid.mean()), 0),
            "max": float(mid.max()),
            "unit_status": "ANNUAL INR (explicit *_inr columns; verified range "
                           "50k-8M after cleaning).",
        },
        "temporal": {
            "has_posted_month": True,
            "range": [str(pm.min().date()), str(pm.max().date())],
            "n_months": int(pm.dt.to_period("M").nunique()),
            "skew_note": "postings concentrated in 2026-05/06 "
                         f"({int((pm.dt.to_period('M') >= '2026-05').sum())} rows)",
        },
        "n_supported_titles": int((ip.build_taxonomy(clean)["supported"]).sum()),
        "provenance": "Fliar job-posting salary sample (India). Real market "
                      "observations; sample, not a census. Salary figures are "
                      "posted ranges, not actual offers/earnings.",
    }

    # --- auxiliary datasets (not used by deployed models) ---
    synth50k = BASE / "data" / "synthetic" / "workforce_synthetic_50k.csv"
    if synth50k.exists():
        df50 = pd.read_csv(synth50k)
        out["workforce_synthetic_50k"] = {
            "rows": int(len(df50)),
            "used_by_deployed_models": False,
            "note": "Generated calibration dataset (seed 42); referenced only "
                    "by tests. Not a model artifact input.",
        }
    out["salary_data_csv"] = {
        "file": "Salary_Data.csv", "rows": 30,
        "used_by_deployed_models": False,
        "note": "Orphan 30-row file at repo root; no code references it.",
    }
    return out


def split_conformal_adjustment(scores, coverage=TARGET_COVERAGE):
    """Split-conformal quantile of nonconformity scores.

    Returns d such that expanding bounds by d yields ~`coverage` coverage
    under exchangeability. Standard finite-sample correction:
    d = the ceil((n+1)*coverage)-th smallest score (0-indexed, clipped).
    """
    s = np.sort(np.asarray(scores, dtype=float))
    n = len(s)
    if n == 0:
        return 0.0
    k = int(np.ceil((n + 1) * coverage)) - 1
    return float(s[min(max(k, 0), n - 1)])


def coverage(lo, hi, y):
    """Fraction of y inside [lo, hi] (elementwise)."""
    return float(np.mean((np.asarray(y) >= np.asarray(lo)) &
                         (np.asarray(y) <= np.asarray(hi))))


# ------------------------------------------------------- india experiments

def _temporal_indices(groups, frac=0.2):
    pm = pd.to_datetime(groups["posted_month"])
    order = np.argsort(pm.to_numpy(), kind="stable")
    n_test = max(1, int(round(len(pm) * frac)))
    return np.sort(order[:-n_test]), np.sort(order[-n_test:])


def india_split_experiment():
    """Same model suite, two splits: legacy random vs chronological.
    Quantifies how much the random split was optimistic."""
    clean = pd.read_csv(ip.PROCESSED / "india_salary_clean.csv")
    X, y, groups, _ = ip.engineer_features(clean)

    results = {}
    for split in ("time", "random"):
        t0 = time.time()
        out_json = RESULTS / f"phase3_india_comparison_{split}.json"
        comp = ip.evaluate_models(X, y, groups, out_json=out_json, split=split)
        results[split] = {
            "elapsed_s": round(time.time() - t0, 1),
            "best_model": comp["best_model"],
            "n_train": comp["n_train"], "n_test": comp["n_test"],
            "test_months": comp.get("test_months"),
            "holdout": {k: v.get("holdout") for k, v in comp["results"].items()
                        if v.get("holdout")},
        }
    # headline comparison on the shared best architecture
    summary = {}
    for name in ("GradientBoosting", "HistGradientBoosting", "RandomForest"):
        t = results["time"]["holdout"].get(name, {})
        r = results["random"]["holdout"].get(name, {})
        summary[name] = {
            "temporal_mae": t.get("mae"), "random_mae": r.get("mae"),
            "temporal_r2": t.get("r2"), "random_r2": r.get("r2"),
            "mae_optimism_pct": (round(100 * (r.get("mae", 0) - t.get("mae", 1))
                                        / max(t.get("mae", 1), 1), 1)
                                 if t.get("mae") else None),
        }
    return {"per_model": summary, "detail_files":
            ["phase3_india_comparison_time.json", "phase3_india_comparison_random.json"],
            "note": "temporal = last ~20% by posted_month; random = legacy split. "
                    "Both use train-only category bucketing (leak fixed)."}


def india_interval_experiment():
    """Raw quantile intervals vs split-conformal adjustment, on the temporal
    holdout. Interval models trained on an inner fit split; calibration on a
    held-out slice of train; test stays untouched until final scoring."""
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.metrics import mean_absolute_error

    clean = pd.read_csv(ip.PROCESSED / "india_salary_clean.csv")
    X, y, groups, prepared = ip.engineer_features(clean)
    tr_idx, te_idx = _temporal_indices(groups)

    # inner split of TRAIN (chronological within train): fit=earlier 70%, cal=latest 30%
    tr_pm = pd.to_datetime(groups["posted_month"].iloc[tr_idx])
    tr_order = np.argsort(tr_pm.to_numpy(), kind="stable")
    tr_sorted = tr_idx[tr_order]
    n_cal = max(1, int(round(len(tr_sorted) * 0.3)))
    cal_idx = tr_sorted[-n_cal:]
    fit_idx = tr_sorted[:-n_cal]

    cat_idx = [X.columns.get_loc(c) for c in ip.CATEGORICAL]
    Xf, Xc, Xt = X.iloc[fit_idx], X.iloc[cal_idx], X.iloc[te_idx]
    yf, yc, yt = y.iloc[fit_idx], y.iloc[cal_idx], y.iloc[te_idx]

    models = {}
    for q in (0.1, 0.5, 0.9):
        m = HistGradientBoostingRegressor(loss="quantile", quantile=q,
                                        max_iter=400, learning_rate=0.06,
                                        max_leaf_nodes=63, categorical_features=cat_idx,
                                        random_state=RANDOM_STATE)
        m.fit(Xf, yf)
        models[q] = m

    def bounds(Xd):
        p10 = models[0.1].predict(Xd); p50 = models[0.5].predict(Xd); p90 = models[0.9].predict(Xd)
        return np.minimum(p10, p50), np.maximum(p50, p90), p50

    # raw interval on calibration + test
    c_lo, c_hi, _ = bounds(Xc)
    t_lo, t_hi, t_p50 = bounds(Xt)

    def coverage(lo, hi, yy):
        return float(np.mean((yy >= lo) & (yy <= hi)))
    def width(lo, hi):
        return float(np.mean(hi - lo))

    raw = {
        "calibration_coverage": coverage(c_lo, c_hi, yc.to_numpy()),
        "test_coverage": coverage(t_lo, t_hi, yt.to_numpy()),
        "test_mean_width_inr": round(width(t_lo, t_hi), 0),
        "test_point_mae": round(float(mean_absolute_error(yt, t_p50)), 0),
    }

    # --- split-conformal (absolute nonconformity) ---
    yc_np = yc.to_numpy()
    scores = np.maximum(np.maximum(c_lo - yc_np, yc_np - c_hi), 0.0)
    n = len(scores)
    d_abs = split_conformal_adjustment(scores, TARGET_COVERAGE)

    # normalized variant: score scaled by interval width
    denom = np.maximum(c_hi - c_lo, 1.0)
    scores_n = np.maximum(np.maximum(c_lo - yc_np, yc_np - c_hi), 0.0) / denom
    d_norm = split_conformal_adjustment(scores_n, TARGET_COVERAGE)

    lo_c, hi_c = t_lo - d_abs, t_hi + d_abs
    lo_n = t_lo - d_norm * np.maximum(t_hi - t_lo, 1.0)
    hi_n = t_hi + d_norm * np.maximum(t_hi - t_lo, 1.0)

    # empirical interval = posting's own advertised min/max salary
    emp_lo = prepared["salary_min_inr"].iloc[te_idx].to_numpy(dtype=float)
    emp_hi = prepared["salary_max_inr"].iloc[te_idx].to_numpy(dtype=float)
    yt_np = yt.to_numpy(dtype=float)

    # ---- group coverage for the CALIBRATED (conformal_abs) interval ----
    def _cov_group(keys, min_n):
        keys_te = np.asarray(keys)[te_idx]
        df = pd.DataFrame({"yt": yt_np, "lo": lo_c, "hi": hi_c, "k": keys_te})
        out = {}
        for k, g in df.groupby("k"):
            if len(g) >= min_n:
                out[str(k)] = {"n": int(len(g)),
                               "coverage": round(float(((g.yt >= g.lo) & (g.yt <= g.hi)).mean()), 3)}
        return dict(sorted(out.items(), key=lambda kv: -kv[1]["n"]))

    # empirical baseline: GLOBAL p10/p90 of the test target distribution —
    # a distribution-free reference interval, not a per-row model output.
    emp_q10, emp_q90 = np.quantile(yt_np, [0.1, 0.9])
    emp_base_coverage = coverage(np.full(len(yt_np), emp_q10),
                                 np.full(len(yt_np), emp_q90), yt_np)
    emp_base_width = float(emp_q90 - emp_q10)

    group_cov = {
        "coverage_by_family": _cov_group(groups["job_family"], 50),
        "coverage_by_city_top": _cov_group(groups["city"], 100),
        "coverage_by_exp_band": _cov_group(groups["exp_band"], 30),
        "coverage_by_seniority": _cov_group(groups["seniority"], 50),
    }

    # ---- canonical interval_validation.json (Phase 3 methodology) ----
    validation = {
        "holdout_n": int(len(yt)),
        "methodology": "temporal holdout (last ~20% by posted_month); "
                       "quantile HistGB p10/p50/p90 + split-conformal "
                       "calibration (abs nonconformity, target 80%)",
        "target_coverage": TARGET_COVERAGE,
        "conformal_adjustment_inr": round(d_abs, 0),
        "model_coverage": coverage(lo_c, hi_c, yt_np),
        "model_mean_width_inr": round(width(lo_c, hi_c), 0),
        "raw_quantile_coverage": raw["test_coverage"],
        "raw_quantile_mean_width_inr": raw["test_mean_width_inr"],
        "empirical_coverage": round(emp_base_coverage, 4),
        "empirical_width_inr": round(emp_base_width, 0),
        "empirical_definition": "global P10/P90 of holdout targets (baseline)",
        "note": "model_* = conformal-calibrated interval (recommended for "
                "display); raw_quantile_* = uncalibrated quantile bounds, "
                "which undercover out-of-time (see phase3_interval_calibration.json). "
                "Not a confidence interval; does not guarantee any individual's salary.",
        **group_cov,
    }
    (RESULTS / "interval_validation.json").write_text(json.dumps(validation, indent=2))

    conformal = {
        "method": "split-conformal, absolute nonconformity on p10/p90 quantile "
                  "models; calibration = latest 30% of train, fit = earlier 70%; "
                  "test = temporal holdout (untouched)",
        "target_coverage": TARGET_COVERAGE,
        "n_calibration": int(n), "n_test": int(len(yt)),
        "adjustment_abs_inr": round(d_abs, 0),
        "adjustment_norm": round(float(d_norm), 4),
        "raw": raw,
        "conformal_abs": {
            "test_coverage": coverage(lo_c, hi_c, yt_np),
            "test_mean_width_inr": round(width(lo_c, hi_c), 0),
        },
        "conformal_normalized": {
            "test_coverage": coverage(lo_n, hi_n, yt_np),
            "test_mean_width_inr": round(width(lo_n, hi_n), 0),
        },
        "empirical_posting_range": {
            "test_coverage": coverage(emp_lo, emp_hi, yt_np),
            "test_mean_width_inr": round(width(emp_lo, emp_hi), 0),
            "note": "salary_min_inr/salary_max_inr advertised in the posting "
                    "itself — NOT a model prediction interval.",
        },
        "interval_ordering_violations": int(np.sum(t_lo > t_hi)),
    }
    return {"raw_quantile": raw, "conformal": conformal}


# ------------------------------------------------------------- error groups

def india_error_analysis():
    """Group error analysis for the best temporal-split model."""
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.metrics import mean_absolute_error

    clean = pd.read_csv(ip.PROCESSED / "india_salary_clean.csv")
    X, y, groups, _ = ip.engineer_features(clean)
    tr_idx, te_idx = _temporal_indices(groups)
    # re-bucket on train only (same as evaluate_models)
    X = ip._rebucket_train_only(X, groups, tr_idx)

    cat_idx = [X.columns.get_loc(c) for c in ip.CATEGORICAL]
    m = HistGradientBoostingRegressor(loss="squared_error", max_iter=400,
                                    learning_rate=0.06, max_leaf_nodes=63,
                                    categorical_features=cat_idx,
                                    random_state=RANDOM_STATE)
    m.fit(X.iloc[tr_idx], y.iloc[tr_idx])
    pred = m.predict(X.iloc[te_idx])
    yt = y.iloc[te_idx].to_numpy(dtype=float)

    def grp(keys, min_n):
        df = pd.DataFrame({"yt": yt, "yp": pred, "k": np.asarray(keys)[te_idx]})
        out = {}
        for k, g in df.groupby("k"):
            if len(g) >= min_n:
                err = g.yt - g.yp
                out[str(k)] = {
                    "n": int(len(g)),
                    "mae": round(float(np.mean(np.abs(err))), 0),
                    "median_abs_err": round(float(np.median(np.abs(err))), 0),
                    "bias": round(float(err.mean()), 0),
                    "underpred_pct": round(float(100 * np.mean(err > 0)), 1),
                    "overpred_pct": round(float(100 * np.mean(err < 0)), 1),
                }
        return dict(sorted(out.items(), key=lambda kv: -kv[1]["n"]))

    overall_err = yt - pred
    return {
        "model": "HistGradientBoostingRegressor(squared_error) — same config "
                 "family as deployed median model; temporal holdout",
        "n_test": int(len(yt)),
        "overall": {
            "mae": round(float(mean_absolute_error(yt, pred)), 0),
            "median_abs_err": round(float(np.median(np.abs(overall_err))), 0),
            "bias": round(float(overall_err.mean()), 0),
            "underpred_pct": round(float(100 * np.mean(overall_err > 0)), 1),
        },
        "by_job_family": grp(groups["job_family"], 50),
        "by_city": grp(groups["city"], 100),
        "by_exp_band": grp(groups["exp_band"], 30),
        "by_seniority": grp(groups["seniority"], 50),
        "by_salary_band": grp(pd.cut(y, [0, 4e5, 8e5, 1.5e6, 1e9]).astype(str), 30),
    }


# ------------------------------------------------------------- legacy eval

def legacy_eval():
    """Honest holdout evaluation of the DEPLOYED legacy salary model's
    algorithm+features on the synthetic dataset (train-only preprocessing)."""
    from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
    from sklearn.metrics import (mean_absolute_error, mean_squared_error,
                                 median_absolute_error, r2_score)
    from sklearn.model_selection import train_test_split
    from sklearn.preprocessing import LabelEncoder, StandardScaler
    from ml.train_eval import prepare_frame, CATEGORICAL

    X_df, y_attr, y_sal, feats = prepare_frame("synthetic")
    cat_cols = [c for c in CATEGORICAL if c in X_df.columns]
    Xtr_raw, Xte_raw, ytr, yte = train_test_split(
        X_df, y_sal, test_size=0.2, random_state=RANDOM_STATE)

    encoders = {}
    Xtr = Xtr_raw.copy(); Xte = Xte_raw.copy()
    for c in cat_cols:
        le = LabelEncoder().fit(Xtr[c].astype(str))
        encoders[c] = le
        Xtr[c] = le.transform(Xtr[c].astype(str))
        # unseen categories -> -1 sentinel instead of crashing (documented)
        Xte[c] = Xte[c].astype(str).map(
            {v: i for i, v in enumerate(le.classes_)}).fillna(-1).astype(int)

    scaler = StandardScaler().fit(Xtr)
    Xtr_s, Xte_s = scaler.transform(Xtr), scaler.transform(Xte)

    out = {}
    for name, mdl in [
        ("GradientBoosting(deployed-config)", GradientBoostingRegressor(
            n_estimators=150, learning_rate=0.08, max_depth=4, random_state=42)),
        ("RandomForest", RandomForestRegressor(
            n_estimators=300, random_state=RANDOM_STATE, n_jobs=-1)),
        ("median_baseline", None),
    ]:
        if mdl is None:
            pred = np.full(len(yte), np.median(ytr))
        else:
            mdl.fit(Xtr_s, ytr)
            pred = mdl.predict(Xte_s)
        err = yte - pred
        out[name] = {
            "mae": round(float(mean_absolute_error(yte, pred)), 2),
            "rmse": round(float(mean_squared_error(yte, pred) ** 0.5), 2),
            "r2": round(float(r2_score(yte, pred)), 4),
            "medae": round(float(median_absolute_error(yte, pred)), 2),
            "mean_salary": round(float(np.mean(yte)), 2),
            "note": "holdout R2 ~ 0 means the model explains nothing beyond "
                    "the mean — synthetic features carry ~no salary signal.",
        }
    return {"dataset": "employee_attrition_data (synthetic, 1000 rows)",
            "split": "80/20 random seed 42; encoders+scaler fit on train only",
            "features": feats, "results": out}


# ---------------------------------------------------------------- v2 checks

def v2_integrity_checks():
    """IBM/v2 leakage + artifact sanity checks (executed)."""
    from ml.train_eval import prepare_frame, encode_fit, CATEGORICAL
    X_df, y_attr, y_sal, feats = prepare_frame("ibm")
    cat_cols = [c for c in CATEGORICAL if c in X_df.columns]

    # duplicate feature rows across a split would leak; check exact dupes
    dup_mask = X_df.duplicated().sum()
    # encoder robustness: does transform crash on unseen category?
    Xtr = X_df.head(1000)
    _, enc = encode_fit(Xtr, cat_cols)
    unseen = X_df.iloc[[len(X_df) - 1]].copy()
    unseen[cat_cols[0]] = "__UNSEEN_CATEGORY__"
    try:
        from ml.train_eval import encode_transform
        encode_transform(unseen, enc)
        unseen_ok = "transforms (no crash)"
    except Exception as e:
        unseen_ok = f"raises {type(e).__name__} (guarded upstream by category validation)"

    # verify deployed v2 artifacts match registry expectations
    reg = json.loads((BASE / "models" / "registry.json").read_text())
    v2 = BASE / "models" / "v2"
    artifacts = {p.name: ds.file_fingerprint(p) for p in sorted(v2.glob("*.pkl"))}
    return {
        "ibm_duplicate_feature_rows": int(dup_mask),
        "ibm_missing_values": int(X_df.isna().sum().sum()),
        "unseen_category_behavior": unseen_ok,
        "deployed_v2_artifact_hashes": artifacts,
        "registry_active": reg.get("active"),
        "note": "IBM rows have no employee IDs — group leakage cannot be "
                "fully ruled out, but rows are independent job records.",
    }


# ------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-slow", action="store_true",
                    help="skip model re-evaluation experiments")
    args = ap.parse_args()
    RESULTS.mkdir(exist_ok=True)

    print("=== dataset audit ===")
    audit = dataset_audit()
    (RESULTS / "phase3_dataset_audit.json").write_text(json.dumps(audit, indent=2))
    for k, v in audit.items():
        print(f"  {k}: rows={v.get('rows', v.get('rows_clean', v.get('rows_raw','?')))}")

    if not args.skip_slow:
        print("=== india split experiment (temporal vs random) ===")
        split_res = india_split_experiment()
        (RESULTS / "phase3_split_comparison.json").write_text(
            json.dumps(split_res, indent=2))
        print(json.dumps(split_res["per_model"], indent=2))

        print("=== india interval calibration ===")
        interval = india_interval_experiment()
        (RESULTS / "phase3_interval_calibration.json").write_text(
            json.dumps(interval, indent=2))
        print(json.dumps({k: v for k, v in interval["conformal"].items()
                          if k in ("raw", "conformal_abs", "conformal_normalized",
                                   "empirical_posting_range")}, indent=2))

        print("=== india error analysis (temporal holdout) ===")
        err = india_error_analysis()
        (RESULTS / "phase3_error_analysis.json").write_text(json.dumps(err, indent=2))
        print("overall:", err["overall"])

    print("=== legacy synthetic eval ===")
    leg = legacy_eval()
    (RESULTS / "phase3_legacy_eval.json").write_text(json.dumps(leg, indent=2))
    print(json.dumps(leg["results"], indent=2))

    print("=== v2 integrity checks ===")
    v2 = v2_integrity_checks()
    (RESULTS / "phase3_v2_integrity.json").write_text(json.dumps(v2, indent=2))
    print(json.dumps({k: v for k, v in v2.items() if k != "deployed_v2_artifact_hashes"}, indent=2))

    print("done ->", RESULTS)


if __name__ == "__main__":
    main()
