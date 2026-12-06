"""Canonical salary representation and money-safe calculations.

Canonical internal representation
---------------------------------
Each salary value travels with an explicit *period*:

- ``"monthly"``  — one month of salary (standard model; dataset currency,
  displayed as USD/month or ₹/month depending on ``salary_unit`` metadata).
- ``"annual"``   — one year of salary, INR (India model; ``inr_annual``).

There is intentionally no hourly support: no model consumes hourly input.

Rules
-----
- Money math uses :class:`decimal.Decimal` internally; floats are only used at
  JSON/ML boundaries.
- Rounding happens ONCE, at output boundaries, to 2 decimal places
  (ROUND_HALF_UP). Intermediate values are never rounded.
- Units are never inferred from magnitude — callers must pass the period that
  was declared by the column name, model metadata, or API field.
- Validation rejects NaN/Infinity, negatives (where invalid), non-numeric
  types, and values above documented business limits.
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

MONTHS_PER_YEAR = 12

# Documented business limits (per-period amounts, in the value's own unit).
MAX_SALARY = Decimal("1000000000")   # 1e9 — far above any realistic salary
MIN_SALARY = Decimal("0")
MAX_INCREMENT_PCT = Decimal("1000")  # scenario percentages
MIN_INCREMENT_PCT = Decimal("-100")  # decreases allowed down to -100%
MAX_PCT_ABS = Decimal("100")

CENT = Decimal("0.01")


class SalaryValidationError(ValueError):
    """Raised when a salary/percentage input fails validation."""


def to_decimal(value, field, *, allow_zero=True, maximum=MAX_SALARY):
    """Coerce *value* to a finite, non-negative Decimal within limits.

    Accepts int/float/str/Decimal. Rejects bool, None, NaN, Infinity,
    negatives (when allow_zero), and values above *maximum*.
    """
    if value is None or isinstance(value, bool):
        raise SalaryValidationError(f"{field} must be a number")
    try:
        d = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError, AttributeError):
        raise SalaryValidationError(f"{field} must be a numeric value")
    if not d.is_finite():
        raise SalaryValidationError(f"{field} must be a finite number")
    floor = MIN_SALARY if allow_zero else Decimal("0.000001")
    if d < floor:
        raise SalaryValidationError(f"{field} must be {'non-negative' if allow_zero else 'positive'}")
    if d > maximum:
        raise SalaryValidationError(f"{field} exceeds the maximum allowed value")
    return d


def validate_percent(value, field="percent", lo=MIN_INCREMENT_PCT, hi=MAX_INCREMENT_PCT):
    """Validate a signed percentage (e.g. 10 = +10%, -5 = -5%). Returns Decimal."""
    if value is None or isinstance(value, bool):
        raise SalaryValidationError(f"{field} must be a number")
    try:
        d = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError, AttributeError):
        raise SalaryValidationError(f"{field} must be a numeric value")
    if not d.is_finite():
        raise SalaryValidationError(f"{field} must be a finite number")
    if not lo <= d <= hi:
        raise SalaryValidationError(f"{field} must be between {lo} and {hi}")
    return d


def to_annual(amount, period):
    """Convert a Decimal salary to annual. *period* must be 'monthly'|'annual'."""
    d = to_decimal(amount, "salary")
    if period == "monthly":
        return d * MONTHS_PER_YEAR
    if period == "annual":
        return d
    raise SalaryValidationError(f"unknown salary period: {period!r}")


def to_monthly(amount, period):
    """Convert a Decimal salary to monthly. *period* must be 'monthly'|'annual'."""
    d = to_decimal(amount, "salary")
    if period == "annual":
        return d / MONTHS_PER_YEAR
    if period == "monthly":
        return d
    raise SalaryValidationError(f"unknown salary period: {period!r}")


def money_out(d):
    """Round a Decimal to 2dp (ROUND_HALF_UP) and return float for JSON."""
    return float(d.quantize(CENT, rounding=ROUND_HALF_UP))


def period_of_salary_unit(salary_unit):
    """Map a model ``salary_unit`` metadata string to 'monthly'|'annual'."""
    if not isinstance(salary_unit, str):
        return "monthly"
    u = salary_unit.lower()
    if "annual" in u or "year" in u or u == "inr_annual":
        return "annual"
    return "monthly"


def currency_symbol(salary_unit):
    """Display currency hint for a salary_unit metadata string.

    Returns "" when the currency is unspecified so the UI shows a bare
    number instead of a false ₹/$ claim."""
    if not isinstance(salary_unit, str):
        return ""
    u = salary_unit.lower()
    if "inr" in u:
        return "₹"
    if u == "monthly_income_dataset_currency":
        return ""  # dataset currency is USD per IBM docs; UI shows 'USD / month'
    return ""      # unspecified/unknown currency — never guess a symbol
