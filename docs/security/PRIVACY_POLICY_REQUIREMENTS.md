# Privacy Policy Requirements

This document states what the application actually does today and the policy
obligations that follow. It is requirements guidance, not legal advice.

## What the app collects (verified)

| Data | Where | Retention |
|---|---|---|
| Prediction inputs (name optional, job attributes, satisfaction, hours) | Request memory only for standard model; **not persisted server-side** | None — `/api/history*` does not exist; `prediction_history` table is never written |
| Same inputs | Browser IndexedDB (`esps-local`) as user-visible history | Until user deletes / clears browser data |
| Bulk upload file contents | Request memory only | Deleted when request ends; never written to disk |
| Bulk results (per-employee rows) | `bulk_jobs.results_json` | Until job TTL expiry (30 min default) or explicit DELETE |
| Bulk summary (counts, dept aggregates) | `bulk_jobs.summary_json` + browser IndexedDB | Same TTL; browser copy persists locally |
| Admin sessions | `sessions` table (token hash, IP, UA, timestamps) | Session lifetime / idle timeout |
| Audit events | `audit_events` (action, username, IP, org, timestamp) | Indefinite — admin surface only |
| Rate-limit counters | `rate_limits` (key, window, count) | ~2 windows, opportunistic cleanup |

## What the app does NOT collect

- No accounts, emails, phone numbers, government IDs, or tracking for public
  users.
- No cookies for public users. The only cookie is `esps_session` (admin), which
  is `HttpOnly; SameSite=Lax; Secure`-on-HTTPS and stores an opaque token —
  never personal data.
- Uploaded spreadsheets are never used for model training.
- Browser history is never transmitted to the server.

## Browser-local storage notice (shown in UI)

The History tab displays: *"Stored privately in this browser (IndexedDB) —
never sent to or shared by the server. Clearing your browser data deletes it
permanently."*

## Policy requirements for production

1. **Privacy policy page** disclosing: categories above, purposes (prediction,
   ephemeral job processing, admin audit), retention periods, and user rights
   (access/deletion = browser controls; no server-side public data exists to
   export or delete).
2. **Cookie disclosure**: only the admin session cookie exists; public users
   get none. If analytics are ever added, disclose and re-evaluate CSP
   (`connect-src`) accordingly.
3. **Data-processing terms**: bulk uploads contain employee data supplied by
   the uploader; the service processes ephemerally — state that uploads are
   not retained beyond the job TTL and not used for training.
4. **Regional notes**: if serving EU/UK users, ephemeral processing + no
   persistent public-user storage substantially limits GDPR scope, but the
   admin/audit tables still contain personal data (usernames, IPs) — document
   lawful basis and retention for those.
5. **Breach contacts / DPO** as required by applicable law.

## Verification

- `tests/test_history_rbac.py` proves predict writes nothing server-side and
  `/api/history*` is gone.
- `tests/test_public_security.py` proves jobs expire, can't be enumerated, and
  carry no public listing.
- Manual: clear site data in browser → history gone; second browser/profile →
  empty history.
