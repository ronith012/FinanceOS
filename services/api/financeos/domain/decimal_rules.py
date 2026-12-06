"""Exact decimal parsing and canonical serialization (05-data-rules.md #4).

Authoritative financial values MUST pass through this module. Binary floats
(float, numpy float64) never decide an authoritative financial result.
"""
from __future__ import annotations

import re
from decimal import ROUND_HALF_EVEN, Context, Decimal, InvalidOperation, localcontext

PRECISION = 34

_INT_RE = re.compile(r"^[+-]?\d+$")
_DECIMAL_RE = re.compile(r"^[+-]?\d+(\.\d+)?$")
_DECIMAL_EXP_RE = re.compile(r"^[+-]?\d+(\.\d+)?[eE][+-]?\d+$")
_THOUSANDS_DECIMAL_RE = re.compile(r"^[+-]?\d{1,3}(,\d{3})*(\.\d+)?$")


def decimal_context() -> Context:
    return Context(prec=PRECISION, rounding=ROUND_HALF_EVEN)


class DecimalParseError(ValueError):
    def __init__(self, raw_text: str, reason: str):
        super().__init__(f"cannot parse decimal '{raw_text}': {reason}")
        self.raw_text = raw_text
        self.reason = reason


def parse_integer(raw_text: str) -> int:
    text = raw_text.strip()
    if not _INT_RE.match(text):
        raise DecimalParseError(raw_text, "not ASCII digits with optional sign")
    return int(text)


def parse_decimal(
    raw_text: str,
    *,
    allow_exponent: bool = False,
    allow_thousands: bool = False,
) -> Decimal:
    """Parse per the canonical decimal rule: optional sign, one dot, no
    locale-ambiguous comma grouping unless explicitly enabled, exponents only
    if explicitly enabled. Canonical storage expands to base-10 (no exponent).
    """
    text = raw_text.strip()
    if not text:
        raise DecimalParseError(raw_text, "empty value")

    if allow_thousands and "," in text:
        if not _THOUSANDS_DECIMAL_RE.match(text):
            raise DecimalParseError(raw_text, "ambiguous thousands-grouped decimal")
        text = text.replace(",", "")
    elif "," in text:
        raise DecimalParseError(raw_text, "comma grouping not enabled for this field")

    if _DECIMAL_EXP_RE.match(text):
        if not allow_exponent:
            raise DecimalParseError(raw_text, "exponent notation not enabled for this field")
    elif not _DECIMAL_RE.match(text):
        raise DecimalParseError(raw_text, "not a plain decimal with optional sign and single dot")

    with localcontext(decimal_context()):
        try:
            value = Decimal(text)
        except InvalidOperation as exc:
            raise DecimalParseError(raw_text, "invalid decimal operation") from exc
    # Expand any exponent form to canonical base-10 (no exponent notation).
    return value.normalize(decimal_context()) if value == 0 else _to_fixed_point(value)


def _to_fixed_point(value: Decimal) -> Decimal:
    sign, digits, exponent = value.as_tuple()
    if exponent >= 0:
        return value
    # Force fixed-point representation without scientific notation.
    quant = Decimal(1).scaleb(exponent)
    with localcontext(decimal_context()):
        return value.quantize(quant)


def canonical_decimal_str(value: Decimal) -> str:
    """Canonical base-10 text, no exponent notation, trailing zeros trimmed
    only for value equality display is handled by callers; storage keeps
    the exact fixed-point text FastAPI/SQLAlchemy persists."""
    text = format(_to_fixed_point(value), "f")
    return text


def scale_by_power10(value: Decimal, power: int) -> Decimal:
    """Apply scale_power10 metadata exactly: canonical = value * 10**power."""
    with localcontext(decimal_context()):
        return _to_fixed_point(value.scaleb(power))


def safe_divide(numerator: Decimal, denominator: Decimal) -> Decimal | None:
    """Division per 05-data-rules.md #4: zero denominator -> None (caller
    attaches ZERO_DENOMINATOR issue), never infinity/NaN."""
    if denominator == 0:
        return None
    with localcontext(decimal_context()):
        return numerator / denominator
