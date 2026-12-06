from decimal import Decimal

import pytest

from financeos.domain.metrics import (
    metric_change_absolute,
    metric_change_percent,
    metric_margin_percent,
    metric_max,
    metric_mean,
    metric_min,
    metric_ratio,
    metric_sum,
)
from financeos.domain.units import UnitValue


def _usd(v, scale=0):
    return (Decimal(v), UnitValue(None, "USD", scale))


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
    unit = UnitValue(None, "USD", 0)
    result = metric_margin_percent(Decimal(10), Decimal(0), unit, unit)
    assert result.value is None
    assert result.issue_code == "ZERO_DENOMINATOR"


def test_margin_percent_known_answer():
    unit = UnitValue(None, "USD", 0)
    result = metric_margin_percent(Decimal(25), Decimal(100), unit, unit)
    assert result.value == Decimal(25)


def test_sum_canonicalizes_mixed_scale_before_adding():
    # 1.2 "millions USD" (scale=6) + 500000 USD (scale=0) = 1,700,000 USD.
    result = metric_sum([_usd("1.2", scale=6), _usd(500000)])
    assert result.value == Decimal(1700000)
    assert result.unit.scale_power10 == 0


def test_mean_canonicalizes_mixed_scale_before_averaging():
    result = metric_mean([_usd("1.2", scale=6), _usd(800000)])
    assert result.value == Decimal(1000000)


def test_min_compares_canonical_amounts_but_preserves_original_scale():
    # 5 "millions" (scale=6) is actually 5,000,000 — bigger than 10 at scale 0.
    small, big = _usd(10), _usd(5, scale=6)
    result = metric_min([small, big])
    assert result.value == Decimal(10)
    assert result.unit.scale_power10 == 0


def test_max_compares_canonical_amounts_and_preserves_winners_scale():
    small, big = _usd(10), _usd(5, scale=6)
    result = metric_max([small, big])
    assert result.value == Decimal(5)
    assert result.unit.scale_power10 == 6


def test_change_absolute_canonicalizes_differing_period_scale():
    unit0 = UnitValue(None, "USD", 0)
    unit6 = UnitValue(None, "USD", 6)
    # current = 2 millions (2,000,000), previous = 1,500,000 at scale 0.
    result = metric_change_absolute(Decimal(2), Decimal(1500000), unit6, unit0)
    assert result.value == Decimal(500000)
    assert result.unit.scale_power10 == 0


def test_change_percent_canonicalizes_differing_period_scale():
    unit0 = UnitValue(None, "USD", 0)
    unit6 = UnitValue(None, "USD", 6)
    # current = 1.1 millions (1,100,000) vs previous 1,000,000 -> +10%.
    result = metric_change_percent(Decimal("1.1"), Decimal(1000000), unit6, unit0)
    assert result.value == Decimal(10)


def test_ratio_canonicalizes_differing_scale():
    unit0 = UnitValue(None, "USD", 0)
    unit3 = UnitValue(None, "USD", 3)
    # numerator = 10 "thousands" (10,000), denominator = 5,000 at scale 0.
    result = metric_ratio(Decimal(10), Decimal(5000), unit3, unit0)
    assert result.value == Decimal(2)


def test_ratio_requires_compatible_dimension():
    with pytest.raises(ValueError):
        metric_ratio(Decimal(10), Decimal(5), UnitValue(None, "USD", 0), UnitValue(None, "EUR", 0))


def test_ratio_known_answer():
    unit = UnitValue(None, "USD", 0)
    result = metric_ratio(Decimal(10), Decimal(5), unit, unit)
    assert result.value == Decimal(2)
