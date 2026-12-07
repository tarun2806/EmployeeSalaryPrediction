# Known Limitations

## Local / code-level (accepted, documented)

- **`app/main.py` is a ~2,600-line monolith** — deliberate: splitting risked
  regressions for cosmetic gain; `wsgi.py` provides the stable entry point.
- **In-process metrics reset** per worker/restart — smoke signals only;
  persistent monitoring is an external setup item.
- **First-hit model warmup ~2–7 s** per process; mitigated by gunicorn
  `preload_app`, still a cold-start cost (serverless amplifies it).
- **Bulk throughput ceiling**: one bulk job per worker slot
  (`BULK_SEM` + `ESPS_BULK_CONCURRENCY=4`); 5k rows ≈ 9–12 s; excess
  uploads get `503 BUSY` by design.
- **604 pytest warnings** — pre-existing deprecations (SQLAlchemy datetime
  adapter, `utcnow()`, sklearn feature names); cosmetic.
- **Bandit**: 2 medium findings reviewed and accepted as false positives
  (internal-literal SQL builder; `"/tmp"` log-check string).
- **Manifest unsigned until release key exists** — checksum gate active;
  Ed25519 signing implemented and tested but no keypair generated yet.
- **ML limitations** (carried from Phase 3): conformal intervals are an
  approximation with seniority-tail undercoverage; regression-to-mean;
  `posted_year` extrapolation; legacy model ~zero demonstrated holdout
  skill (documented honestly in `legacy_meta.json`); India model is
  salary-only; temporal retraining/drift monitoring pending.
- **CDN dependencies** (Tailwind, Chart.js, Google Fonts) — supply-chain
  surface; self-hosting recommended.
- **Deferred E2E coverage**: expired-token UI, rate-limit UI, India-variant
  predict, xlsx upload path in browser, axe scan, visual baselines.

## External / infrastructure (pending owner action)

- No production host, database, DNS, TLS, or Cloudflare configuration.
- No backups/PITR configured; restore drill not run against real PG.
- No monitoring/alerting wired (plan documented only).
- No cleanup scheduler installed.
- GitHub Actions first runs pending observation on the pushed branches.
- Vercel production deploy not performed; `vercel.json` targets serverless
  which is documented as non-preferred for this workload.
