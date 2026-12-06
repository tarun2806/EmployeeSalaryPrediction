# Request Timeouts & Resource Protection

## What Flask can and cannot enforce

Flask/Werkzeug does **not** provide a hard per-request wall-clock timeout —
a running Python function cannot be safely killed mid-execution. Timeouts
must come from the layers above:

| Layer | Mechanism | Where configured |
|---|---|---|
| WSGI server | gunicorn `--timeout 30` (worker kill), uWSGI `harakiri` | deployment command |
| Reverse proxy / platform | Vercel function `maxDuration`, Cloudflare proxy timeout (100s), nginx `proxy_read_timeout` | platform config — **not changed in Phase 4** |
| Application | bounded work: upload size, row/col/cell caps, bulk semaphore, rate limits, bounded cleanup batches | this repo |

## Application-level limits (implemented & tested)

| Resource | Limit | Enforcement |
|---|---|---|
| Request body | 5 MB (`MAX_CONTENT_LENGTH`) | Flask/Werkzeug 413 |
| Upload rows | 5,000 | `_read_upload` → 413 TOO_MANY_ROWS |
| Upload cols / cell chars | 100 / 2,000 | `_check_df_limits` → 422 |
| XLSX decompression | 64 MB uncompressed | `_check_xlsx_zip` → 413 |
| Concurrent bulk jobs | `ESPS_BULK_CONCURRENCY`=4 | `BULK_SEM` → 503 BUSY |
| Per-endpoint request rates | see RATE_LIMITING_ARCHITECTURE.md | 429 + Retry-After |
| Cleanup work per run | 500/500/1000 rows | `run_cleanup` batch caps |
| DB pool wait | 10s (PG) | `pool_timeout` → controlled error |
| DB busy (SQLite) | 30s driver timeout | `connect_args.timeout` |

## Measured workload (local dev machine, legacy model)

- `/api/predict`: p50 ≈ 18 ms warm; worst observed ≈ 3.8 s (first-call SHAP
  explainer initialization — one-time per process).
- `/api/bulk/process` @ 5,000 rows: ≈ **8.7 s** end-to-end (parse + validate
  + predict + JSON persist).
- XLSX export (5,000 rows): ≈ 1.3 s.
- `/api/ready`, `/api/health`: single `SELECT 1` + cached model check — ms.

## Deployment guidance

- **gunicorn**: `--timeout 60 --workers 2` comfortably covers the 8.7s bulk
  worst case with headroom; workers >1 require `ESPS_SECRET_KEY` set (already
  required in production) and a real DB.
- **Vercel serverless**: function `maxDuration` must exceed ~10s for bulk;
  the platform default may be lower — set explicitly in `vercel.json`
  (deployment change, deferred). Ephemeral `/tmp` SQLite means jobs vanish
  on cold starts — production needs `ESPS_DATABASE_URL`.
- **Cloudflare**: 100s proxy timeout is not the binding constraint; the
  8.7s bulk path fits comfortably.
- Do NOT raise `MAX_BULK_ROWS` without re-measuring: processing time scales
  ~linearly with rows.

## Client disconnects

Flask/Werkzeug detects disconnects only at response-write time; a client
abandoning a bulk upload wastes up to one semaphore slot for the request
duration — bounded by `BULK_CONCURRENCY`, so worst case is 4 wasted slots.
Documented; no action needed at this scale.
