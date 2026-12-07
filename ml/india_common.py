"""Shared contract between the India training pipeline and production inference.

Single source of truth for the pieces BOTH sides must agree on byte-for-byte:
text normalisation used for job-title alias matching, the minimum title
support threshold, the experience-band -> midpoint-years map, the seniority
vocabulary, and the processed-data directory path.

``india_infer`` (production inference, imported by the Flask app) depends ONLY
on this module — never on ``india_pipeline`` (the trainer). ``india_pipeline``
imports these names back so ``ip.X`` attribute access keeps working for
tests and audit scripts.
"""
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PROCESSED = BASE / "data" / "processed"

MIN_TITLE_SUPPORT = 5           # titles with fewer obs are "unsupported"
EXP_BAND_MID_YEARS = {"0-1 yrs": 0.5, "2-3 yrs": 2.5, "4-6 yrs": 5.0,
                      "7-10 yrs": 8.5, "11-15 yrs": 13.0, "16+ yrs": 18.0}
SENIORITY_LEVELS = ["entry", "mid", "senior", "lead", "manager",
                    "director", "executive", "intern", "unknown"]


def _norm_text(s):
    if not isinstance(s, str):
        return ""
    s = s.strip().lower()
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s)
    return s
