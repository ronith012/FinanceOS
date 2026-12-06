from decimal import Decimal

import pytest

from financeos.domain.decimal_rules import (
    DecimalParseError,
    canonical_decimal_str,
    parse_decimal,
    parse_integer,
    safe_divide,
    scale_by_power10,
)


def test_parse_plain_decimal():
    assert parse_decimal("123.45") == Decimal("123.45")
    assert parse_decimal("-0.5") == Decimal("-0.5")


def test_rejects_comma_grouping_by_default():
    with pytest.raises(DecimalParseError):
        parse_decimal("1,234.56")


def test_allows_thousands_when_enabled():
    assert parse_decimal("1,234.56", allow_thousands=True) == Decimal("1234.56")


def test_rejects_exponent_by_default():
    with pytest.raises(DecimalParseError):
        parse_decimal("1.5e3")


def test_allows_exponent_when_enabled_and_expands_to_base10():
    value = parse_decimal("1.5e3", allow_exponent=True)
    assert canonical_decimal_str(value) == "1500"
    assert "e" not in canonical_decimal_str(value).lower()


def test_canonical_str_has_no_exponent_for_tiny_values():
    value = parse_decimal("0.0000001")
    assert canonical_decimal_str(value) == "0.0000001"


def test_parse_integer_rejects_decimal():
    with pytest.raises(DecimalParseError):
        parse_integer("12.3")


def test_safe_divide_zero_denominator_is_none():
    assert safe_divide(Decimal(10), Decimal(0)) is None


def test_safe_divide_exact():
    assert safe_divide(Decimal(10), Decimal(4)) == Decimal("2.5")


def test_scale_by_power10():
    assert scale_by_power10(Decimal("12.3"), 6) == Decimal("12300000")
