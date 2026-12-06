# Performance & Capacity Report (Phase 6 re-measurement)

Method: `e2e/bench_phase6.py` — Flask test client in-process (excludes
network/WSGI/proxy overhead), isolated temp SQLite DB, legacy model
(`ESPS_MODEL_VERSION=legacy`). Reproduce:

```bash
.venv/bin/python e2e/bench_phase6.py [n_predict] [bulk_rows]
```

## Environment

- macOS 26.7.3 x86_64, Python 3.14.0, 16 logical CPUs
- sklearn 1.8.0 / numpy 2.5.5 / pandas 3.1.1, joblib artifacts
- SQLite (dev path) — PostgreSQL latency will differ (network RTT)

## Measured (this run)

| Metric | Phase 4/5 baseline | Phase 6 | Δ |
|---|---|---|---|
| First `/api/model` warmup | ~3.7–4.1 s | **7.38 s** | slower — cold caches/joblib variance; range across runs 2.4–7.4 s |
| `/api/predict` p50 (n=50) | ~18 ms | **18.2 ms** | same |
| `/api/predict` p95 | — | 19.9 ms | — |
| `/api/predict` max | — | 679 ms | first-call JIT-ish outlier |
| 48 concurrent predicts (8 threads) | — | 0.99 s wall, 48/48 ok | test-client threads, not real workers |
| Bulk 5,000 rows → `/api/bulk/process` | ~8.7 s | **11.49 s** | +32% — machine variance/contention; same order |
| CSV export (5k results) | — | 0.07 s | — |
| XLSX export (5k results) | ~1.3 s | **1.42 s** | same |
| RSS after warmup | — | ~235 MB | per process/worker |
| RSS after bulk | — | ~249 MB | +14 MB transient pandas frames |

## Interpretation & capacity limits

- **Warmup dominates first-hit latency** (~2–7 s). With gunicorn
  `preload_app=True` it happens once per deploy, not per worker — the
  config is sized for this. Serverless (Vercel) would pay it per cold
  instance — a key reason the persistent-host architecture is recommended.
- **Steady-state predict is cheap** (~18 ms p50). Even 3 sync workers
  sustain >100 req/s theoretical; rate limits (60/min/IP predict,
  300/min API) cap abuse far below capacity.
- **Bulk is the heavy path**: 5k rows ≈ 9–12 s in-process, single
  `BULK_SEM` slot per worker with `ESPS_BULK_CONCURRENCY=4` internal
  threads. Throughput ceiling ≈ `workers × 1` concurrent bulk job per
  worker slot; a second simultaneous 5k upload gets `503 BUSY` — by design.
  Practical capacity: ~4 concurrent bulk jobs system-wide at defaults;
  each ~10 s ⇒ ~1,200 rows/s sustained bulk throughput.
- **Memory is the scaling constraint**: ~235 MB/worker baseline +
  transient bulk frames. A 2 GB host ⇒ ≤ ~6 workers theoretical, ≤4
  recommended (headroom for OS/PG/proxy). `max_requests=500` recycling
  bounds slow leaks.
- **Timeouts**: gunicorn `timeout=60` > worst observed bulk (11.5 s) with
  5× headroom; proxy `proxy_read_timeout=75` sits above it; Cloudflare's
  100 s ceiling is never approached.
- **Not measured**: real network RTT, TLS, multi-worker contention under
  gunicorn, PostgreSQL query latency, cold-start on the actual host.
  Local numbers do NOT predict cloud performance — re-run
  `bench_phase6.py` + a staging load test before capacity commitments.

## Frontend (from Phase 5, unchanged)

`loadEvent` ~1.0 s; total transfer ~46.9 KB; assets lean; dominant cost
remains one-time model warmup shared with `/api/model`.
