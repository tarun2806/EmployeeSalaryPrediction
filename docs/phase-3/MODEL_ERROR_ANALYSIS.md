# Model Error & Bias Analysis

Source: `ml_results/phase3_error_analysis.json` — HistGradientBoostingRegressor
(squared-error, same config family as deployed) on the temporal holdout,
n=2,234. Overall: MAE ₹470,344; median abs err ₹188,854; bias +₹8,567;
underprediction 43.0% / overprediction 57.0%.

Interpretation: median error (~₹189k) is less than half the MAE — errors are
right-skewed; a minority of large misses (senior/high-salary roles) drive MAE.

## By experience band

| Band | n | MAE (₹) | MedAE (₹) | Bias (₹) | Under% |
|---|---|---|---|---|---|
| 0-1 yrs | 1,106 | 166,981 | 105,602 | +6,579 | 42.8 |
| 2-3 yrs | 415 | 446,061 | 237,309 | +101,539 | 40.2 |
| 4-6 yrs | 375 | 775,096 | 614,282 | −23,375 | 42.9 |
| 7-10 yrs | 260 | 1,054,885 | 904,680 | −77,949 | 46.2 |
| 11-15 yrs | 59 | 1,474,138 | 1,115,661 | +3,088 | 55.9 |

Errors grow steeply with seniority — expected: salary variance grows with
experience and senior roles are rarer in training data. The 11-15 yrs band has
only n=59 — treat its numbers as indicative, not conclusive.

## By job family (n≥50)

Worst MAE: `other` ₹604k (n=460 — heterogeneous catch-all), `software-eng`
₹622k (n=309), `finance` ₹653k (n=119), `data` ₹601k (n=61). Best:
`customer-service` ₹124k, `admin` ₹264k, `marketing` ₹219k.
Software-eng underpredicts on average (−₹56k bias) but overpredicts 61.5% of
the time — high variance, not systematic bias.

## By city (top cities, n≥100)

Bengaluru worst (₹666k MAE, −₹90k bias — underpredicts senior tech salaries);
Mumbai ₹457k with +₹168k bias (overpredicts); metros dominate errors because
they host the highest-variance roles. Smaller cities (Ahmedabad ₹232k) are
easier.

## By salary band (actual target) — key finding

| Actual salary band | n | MAE (₹) | Bias (₹) | Underpred% |
|---|---|---|---|---|
| ≤ ₹4L | 1,064 | 209,003 | −168,967 | 27.3 (overpredicts 72.7%) |
| ₹4–8L | 509 | 373,552 | −198,081 | 46.0 |
| ₹8–15L | 212 | 650,165 | −253,291 | 42.5 |
| > ₹15L | 449 | 1,114,466 | **+787,174** | **76.8** |

**Regression-to-mean effect**: low salaries are overpredicted (72.7% of the
time), high salaries (>₹15L) are underpredicted 76.8% of the time with +₹787k
mean bias. This is the dominant error pattern — tree models shrink extremes.
Users seeing predictions for senior roles should expect systematic
under-estimation; documented in model caveats.

## Limitations

- No protected-demographic features exist in the dataset (no gender/age/caste)
  — demographic fairness analysis is **not possible** with this data and no
  fairness claims are made.
- Group sizes below ~50 are excluded; small-group numbers would be noise.
- Errors measured on *posted salary midpoints*, which are themselves noisy
  (advertised ranges ≠ offers).
