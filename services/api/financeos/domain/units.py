"""Unit and currency compatibility rules (05-data-rules.md #3).

No automatic exchange rate lookup, historical FX, inflation adjustment, or
currency conversion exists anywhere in this module or its callers.
"""
from __future__ import annotations

from dataclasses import dataclass

_CURRENCY_ALIASES = {
    "US DOLLAR": "USD",
    "USD": "USD",
    "US DOLLARS": "USD",
    "EURO": "EUR",
    "EUR": "EUR",
    "EUROS": "EUR",
    "BRITISH POUND": "GBP",
    "GBP": "GBP",
    "JAPANESE YEN": "JPY",
    "JPY": "JPY",
}


def canonical_currency_code(raw: str | None) -> str | None:
    """Deterministic alias normalization only; never guesses from symbols
    like '$'. Returns None (unknown/unmapped) rather than raising, so the
    caller can keep the raw label without rejecting the dataset."""
    if raw is None:
        return None
    key = raw.strip().upper()
    return _CURRENCY_ALIASES.get(key)


@dataclass(frozen=True)
class UnitValue:
    unit_code: str | None
    currency_code: str | None
    scale_power10: int = 0


def currency_compatible(a: UnitValue, b: UnitValue) -> bool:
    """Currency codes must be explicit and equal for currency arithmetic.
    Different currencies can never be summed/averaged/ratioed together."""
    if a.currency_code is not None or b.currency_code is not None:
        return a.currency_code is not None and a.currency_code == b.currency_code
    return True


def unit_compatible(a: UnitValue, b: UnitValue) -> bool:
    """Same-dimension check for non-currency unit codes. Unknown/unlabeled
    units are only compatible with themselves (exact label match)."""
    if a.unit_code is None and b.unit_code is None:
        return True
    return a.unit_code == b.unit_code


def group_compatible(a: UnitValue, b: UnitValue) -> bool:
    return currency_compatible(a, b) and unit_compatible(a, b)
