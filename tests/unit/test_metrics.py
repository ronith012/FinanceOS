from decimal import Decimal

import pytest

from financeos.domain.metrics import (
    metric_change_percent,
    metric_margin_percent,
    metric_mean,
    metric_ratio,
    metric_sum,
)
from financeos.domain.units import UnitValue


def _usd(v):
    return (Decimal(v), UnitValue(None, "USD", 0))


def test_sum_known_answer():
    result = metric_sum([_usd(1000000), _usd(1200000)])
    assert result.value == Decimal(2200000)
    assert result.valid_count == 2
    assert result.missing_count == 0


def test_mean_known_answer():
    result = metric_mean([_usd(1000000), _usd(1200000)])
    assert result.value == Decimal(1100000)


def test_sum_excludes_missing_without_treating_as_zero():
    result = metric_sum([_usd(100), (None, UnitValue(None, "USD", 0))])
    assert result.value == Decimal(100)
    assert result.valid_count == 1
    assert result.missing_count == 1


def test_sum_all_missing_is_null():
    result = metric_sum([(None, UnitValue(None, "USD", 0))])
    assert result.value is None


def test_sum_rejects_mixed_currency():
    with pytest.raises(ValueError):
        metric_sum([_usd(100), (Decimal(50), UnitValue(None, "EUR", 0))])


def test_change_percent_zero_baseline_is_null_with_issue():
    result = metric_change_percent(Decimal(10), Decimal(0), UnitValue(None, "USD", 0))
    assert result.value is None
    assert result.issue_code == "ZERO_DENOMINATOR"


def test_change_percent_known_answer():
    result = metric_change_percent(Decimal(110), Decimal(100), UnitValue(None, "USD", 0))
    assert result.value == Decimal(10)


def test_margin_percent_zero_denominator_is_null():
    result = metric_margin_percent(Decimal(10), Decimal(0), "USD")
    assert result.value is None
    assert result.issue_code == "ZERO_DENOMINATOR"


def test_ratio_requires_compatible_dimension():
    with pytest.raises(ValueError):
        metric_ratio(Decimal(10), Decimal(5), UnitValue(None, "USD", 0), UnitValue(None, "EUR", 0))


def test_ratio_known_answer():
    unit = UnitValue(None, "USD", 0)
    result = metric_ratio(Decimal(10), Decimal(5), unit, unit)
    assert result.value == Decimal(2)
