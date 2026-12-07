# Upload & Bulk-Job Security

## Pipeline

```
upload → extension check → size cap → magic bytes → (xlsx: zip-bomb check)
       → pandas parse → row/col/cell limits → per-row validation → predict
       → ephemeral BulkJob (token_hash + expires_at) → token-gated detail/
         scenario/export/delete → TTL sweep deletes row
```

Nothing is written to disk at any point. The DataFrame lives in request memory
only. Uploaded rows are never used for model training and never appear in
logs, audit details, or API responses beyond the originating token holder's
job view.

## Limits (constants in `app/main.py`)

| Control | Value | Rejection |
|---|---|---|
| Request body | 5 MB (`MAX_CONTENT_LENGTH`) | 413 |
| Rows | 5,000 (`MAX_BULK_ROWS`) | 413 |
| Columns | 100 (`MAX_BULK_COLS`) | 422 |
| Cell string length | 2,000 chars (`MAX_CELL_CHARS`) | 422 |
| XLSX uncompressed total | 64 MiB (`XLSX_MAX_UNCOMPRESSED`) | 413 |
| Concurrent bulk jobs | 4 (`ESPS_BULK_CONCURRENCY`) | 503 |
| Job TTL | 30 min (`ESPS_BULK_JOB_TTL_MINUTES`) | 404 after expiry |
| Rate | 20/min per IP (`bulkproc`, `bulk`) | 429 + Retry-After |

## Validation details

- **Filename/MIME untrusted**: extension selects parser only; content decides
  validity. `.csv` must not start with `PK` or contain NUL bytes; `.xlsx` must
  start with `PK` and be a readable zip.
- **Zip-bomb guard**: `zipfile.infolist()` summed `file_size` is checked before
  `pd.read_excel` decompresses anything.
- **Parser safety**: exceptions → generic 422 `MALFORMED_FILE`; no parser
  internals or paths leak.
- **Formula injection**: `_safe_cell()` prefixes `'` to exported cells starting
  with `= + - @` in CSV and XLSX exports (regression-tested).
- **Path traversal**: filenames are stored truncated to 255 chars and only ever
  used in `Content-Disposition` attachment names and JSON — never joined to a
  filesystem path.

## Job isolation

- Token = `secrets.token_urlsafe(24)` (192 bits); DB stores SHA-256 only.
- No listing endpoint exists; `/api/bulk/jobs` → 404.
- Every failure mode (unknown/malformed/expired/wrong-type token) → identical
  404 `NOT_FOUND`; job DB ids are not usable as tokens.
- Scenario writes `scenario_json` on the same token-gated row; export requires
  the token; delete revokes immediately.
- Sweep runs on every job access and process call; expired rows are hard-deleted.

## Model manifest regeneration

After legitimately retraining models, regenerate the integrity manifest:

```bash
cd models && find . -type f ! -name SHA256SUMS ! -name '.DS_Store' \
  | sed 's|^\./||' | sort | \
  while read f; do shasum -a 256 "$f" | awk -v f="$f" '{print $1"  "f}'; done \
  > SHA256SUMS
```

Commit the updated `SHA256SUMS` with the new artifacts. `load_all()` refuses to
serve models if any listed file is missing or altered.
