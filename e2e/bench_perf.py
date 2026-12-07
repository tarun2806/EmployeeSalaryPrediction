#!/usr/bin/env python3
"""Phase 6 backend performance/capacity benchmark.

Runs against an isolated temp SQLite DB via the Flask test client (no server
process). Measures:
  - first-call model warmup (/api/model)
  - /api/predict latency p50/p95/max over N requests (rate-limit table reset
    between phases so limits don't distort measurements)
  - concurrent predictions (8 threads)
  - 5,000-row bulk upload -> /api/bulk/process wall time
  - CSV and XLSX export wall time for that job
  - process RSS before/after (resource module, macOS/Linux)

Hardware/env are printed; local numbers are NOT cloud predictions.

Usage: .venv/bin/python e2e/bench_perf.py [n_predict] [bulk_rows]
"""
import io, json, os, platform, statistics, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

tmp = tempfile.mkdtemp(prefix="esps_bench_")
os.environ["ESPS_DB_PATH"] = str(Path(tmp) / "bench.db")
os.environ["ESPS_MODEL_VERSION"] = "legacy"
os.environ["ESPS_SECRET_KEY"] = "bench-secret"
os.environ["ESPS_ADMIN_PASSWORD"] = "bench-admin-pass-123"

from app import create_app, db  # noqa: E402
from app.db_models import RateLimitHit  # noqa: E402

N_PREDICT = int(sys.argv[1]) if len(sys.argv) > 1 else 50
BULK_ROWS = int(sys.argv[2]) if len(sys.argv) > 2 else 5000

PAYLOAD = {"Name": "Bench", "Age": 30, "Gender": "Male",
           "Department": "Engineering", "Job_Title": "Engineer",
           "Experience": 5, "Promotion": "No", "Satisfaction": 0.7, "Hours": 160}

BULK_HDR = ("Employee_ID,Age,Gender,Department,Job_Title,Years_At_Company,"
            "Satisfaction_Level,Monthly_Hours,Last_Promotion_Years")
DEPTS = ["Engineering", "Sales", "HR", "Finance"]
TITLES = ["Engineer", "Analyst", "Manager", "Accountant"]


def bulk_csv(n):
    lines = [BULK_HDR]
    for i in range(n):
        lines.append(f"E{i:05d},{25 + i % 40},{'Male' if i % 2 else 'Female'},"
                     f"{DEPTS[i % 4]},{TITLES[i % 4]},{i % 20},{0.3 + (i % 7) / 10},"
                     f"{140 + i % 60},{i % 6}")
    return "\n".join(lines)


def reset_limits(app):
    with app.app_context():
        RateLimitHit.query.delete()
        db.session.commit()


def rss_mb():
    try:
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)
    except Exception:
        return -1


def main():
    print("== Phase 6 backend benchmark ==")
    print("python", platform.python_version(), "|", platform.platform(),
          "|", platform.processor() or "cpu n/a", "| cpus:", os.cpu_count())
    app = create_app(testing=True)
    c = app.test_client()

    t0 = time.perf_counter()
    r = c.get("/api/model")
    warmup = time.perf_counter() - t0
    print(f"warmup /api/model: {warmup:.2f}s (status {r.status_code})")

    rss_after_warm = rss_mb()

    lat = []
    for _ in range(N_PREDICT):
        t = time.perf_counter()
        r = c.post("/api/predict", json=PAYLOAD)
        lat.append((time.perf_counter() - t) * 1000)
        if r.status_code != 200:
            print("predict failed:", r.status_code, r.get_json()); break
    lat.sort()
    p50 = statistics.median(lat)
    p95 = lat[int(len(lat) * 0.95) - 1] if lat else -1
    print(f"predict n={len(lat)} p50={p50:.1f}ms p95={p95:.1f}ms "
          f"max={max(lat):.1f}ms")

    reset_limits(app)
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=8) as ex:
        codes = list(ex.map(lambda _: c.post("/api/predict", json=PAYLOAD).status_code,
                            range(48)))
    conc = time.perf_counter() - t0
    ok = sum(1 for x in codes if x == 200)
    print(f"concurrent predict: 48 req / 8 threads in {conc:.2f}s "
          f"({ok} ok, {48 - ok} limited/err)")

    reset_limits(app)
    csv_data = bulk_csv(BULK_ROWS)
    t0 = time.perf_counter()
    r = c.post("/api/bulk/process",
               data={"file": (io.BytesIO(csv_data.encode()), "bench.csv")},
               content_type="multipart/form-data")
    bulk_t = time.perf_counter() - t0
    print(f"bulk {BULK_ROWS} rows: {bulk_t:.2f}s status={r.status_code}")
    job = None
    if r.status_code == 200:
        job = r.get_json()
        print("  summary:", json.dumps({k: job.get(k) for k in
              ("summary", "salary_period")}))
        token = job.get("job_token") or job.get("token")
        if token:
            for fmt in ("csv", "xlsx"):
                t = time.perf_counter()
                er = c.get(f"/api/bulk/jobs/{token}/export?format={fmt}")
                dt = time.perf_counter() - t
                print(f"  export {fmt}: {dt:.2f}s status={er.status_code} "
                      f"bytes={len(er.data)}")
    rss_after_bulk = rss_mb()
    print(f"RSS after warmup={rss_after_warm:.0f}MB after_bulk={rss_after_bulk:.0f}MB")
    print("note: test-client in-process timing; excludes network/WSGI overhead.")


if __name__ == "__main__":
    main()
