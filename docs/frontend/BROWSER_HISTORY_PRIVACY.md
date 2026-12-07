# Browser History Privacy

## Storage model (unchanged, verified)

- **IndexedDB** `esps-local` v1, two object stores: `predictions`
  (individual-prediction summaries) and `bulks` (bulk-job *summaries* only —
  filename, counts, aggregate dept stats; never uploaded sheets or per-employee
  rows).
- Cookies: none used for history; no employee data in cookies.
- `localStorage`/`sessionStorage`: **not used at all** (verified by grep) —
  bulk capability tokens live only in page memory.
- In-memory fallback when IndexedDB is unavailable (private mode): data lasts
  for the page session only; UI shows an explicit notice.

## UX

- History tab explains the privacy model inline; per-record Delete + "Clear
  all" (native confirm) for both stores; bulk summaries now individually
  deletable (`LocalHistory.deleteBulk`).
- Pagination (20/page) + name search; informative empty states.
- Storage-unavailable notice (`#historyStorageNote`) appears when
  `LocalHistory.isPersistent()` is false.

## Two-profile isolation — verified (e2e/profile_isolation.py, 11/11 PASS)

Separate Playwright browser contexts = independent storage partitions
(equivalent to two browser profiles on the same machine):

| Check | Result |
|-------|--------|
| A saves prediction → visible in A's IndexedDB (`idb=1`) | PASS |
| A's history survives reload | PASS |
| B (fresh context) sees zero of A's records | PASS |
| B's own prediction independent; A unaffected | PASS |
| A clears all → B's record intact | PASS |
| IndexedDB deleted → in-session storage works, notice shown | PASS |
| Fallback data does NOT survive reload | PASS |

Note: automation used two browser *contexts*; a literal two-OS-profile manual
pass was not repeated, but context isolation is the same storage boundary
Chromium enforces per profile.
