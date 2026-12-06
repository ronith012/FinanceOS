"""Versioned deterministic metric registry (05-data-rules.md #5).

MetricRegistry.get(metric_id, version) and Metric.run(input, parameters) ->
ResultSet (02-architecture.md #5). No clock, random, network, or locale
dependence. Null propagation: missing inputs never become zero; division by
zero yields null + ZERO_DENOMINATOR, never infinity/NaN.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Callable

from decimal import localcontext

from .decimal_rules import decimal_context, safe_divide, scale_by_power10
from .units import UnitValue, currency_compatible, group_compatible

METRIC_ENGINE_VERSION = "metric-engine-v1"


@dataclass
class MetricResult:
    value: Decimal | None
    valid_count: int
    missing_count: int
    unit: UnitValue
    issue_code: str | None = None


def _require_compatible(values: list[tuple[Decimal | None, UnitValue]]) -> UnitValue:
    non_null = [u for v, u in values if v is not None]
    if not non_null:
        return UnitValue(None, None, 0)
    first = non_null[0]
    for u in non_null[1:]:
        if not group_compatible(first, u):
            raise ValueError("incompatible units/currencies for aggregation; group separately")
    return first


def _canonical(value: Decimal, unit: UnitValue) -> Decimal:
    """05-data-rules.md #3: convert a displayed value to its canonical base
    amount (scale_power10 applied) before any arithmetic touches it."""
    return scale_by_power10(value, unit.scale_power10)


def metric_count(values: list[tuple[Decimal | None, UnitValue]]) -> MetricResult:
    valid = [v for v, _ in values if v is not None]
    return MetricResult(Decimal(len(valid)), len(valid), len(values) - len(valid), UnitValue(None, None, 0))


def metric_sum(values: list[tuple[Decimal | None, UnitValue]]) -> MetricResult:
    unit = _require_compatible(values)
    valid = [(v, u) for v, u in values if v is not None]
    missing = len(values) - len(valid)
    if not valid:
        return MetricResult(None, 0, missing, unit)
    with localcontext(decimal_context()):
        total = sum((_canonical(v, u) for v, u in valid), start=Decimal(0))
    return MetricResult(total, len(valid), missing, UnitValue(unit.unit_code, unit.currency_code, 0))


def metric_mean(values: list[tuple[Decimal | None, UnitValue]]) -> MetricResult:
    unit = _require_compatible(values)
    valid = [(v, u) for v, u in values if v is not None]
    missing = len(values) - len(valid)
    if not valid:
        return MetricResult(None, 0, missing, unit)
    with localcontext(decimal_context()):
        total = sum((_canonical(v, u) for v, u in valid), start=Decimal(0))
    mean = safe_divide(total, Decimal(len(valid)))
    return MetricResult(mean, len(valid), missing, UnitValue(unit.unit_code, unit.currency_code, 0))


def metric_min(values: list[tuple[Decimal | None, UnitValue]]) -> MetricResult:
    unit = _require_compatible(values)
    valid = [(v, u) for v, u in values if v is not None]
    missing = len(values) - len(valid)
    if not valid:
        return MetricResult(None, 0, missing, unit)
    # Compare canonical (scale-applied) amounts, but return the winning
    # entry's own original value/scale: min/max surface a real data point,
    # not a combined computation, so its display scale is preserved as-is.
    best_value, best_unit = min(valid, key=lambda pair: _canonical(pair[0], pair[1]))
    return MetricResult(best_value, len(valid), missing, best_unit)


def metric_max(values: list[tuple[Decimal | None, UnitValue]]) -> MetricResult:
    unit = _require_compatible(values)
    valid = [(v, u) for v, u in values if v is not None]
    missing = len(values) - len(valid)
    if not valid:
        return MetricResult(None, 0, missing, unit)
    best_value, best_unit = max(valid, key=lambda pair: _canonical(pair[0], pair[1]))
    return MetricResult(best_value, len(valid), missing, best_unit)


def metric_change_absolute(
    current: Decimal | None,
    previous: Decimal | None,
    current_unit: UnitValue,
    previous_unit: UnitValue | None = None,
) -> MetricResult:
    previous_unit = previous_unit if previous_unit is not None else current_unit
    out_unit = UnitValue(current_unit.unit_code, current_unit.currency_code, 0)
    if current is None or previous is None:
        return MetricResult(None, 0 if previous is None else 1, 1 if previous is None else 0, out_unit)
    cur = _canonical(current, current_unit)
    prev = _canonical(previous, previous_unit)
    return MetricResult(cur - prev, 2, 0, out_unit)


def metric_change_percent(
    current: Decimal | None,
    previous: Decimal | None,
    current_unit: UnitValue,
    previous_unit: UnitValue | None = None,
) -> MetricResult:
    previous_unit = previous_unit if previous_unit is not None else current_unit
    if current is None or previous is None:
        return MetricResult(None, 0, 1, UnitValue(None, "%", 0))
    prev = _canonical(previous, previous_unit)
    if prev == 0:
        return MetricResult(None, 2, 0, UnitValue(None, "%", 0), issue_code="ZERO_DENOMINATOR")
    cur = _canonical(current, current_unit)
    pct = safe_divide((cur - prev), abs(prev))
    if pct is None:
        return MetricResult(None, 2, 0, UnitValue(None, "%", 0), issue_code="ZERO_DENOMINATOR")
    return MetricResult(pct * Decimal(100), 2, 0, UnitValue(None, "%", 0))


def metric_margin_percent(
    numerator: Decimal | None, denominator: Decimal | None, numerator_unit: UnitValue, denominator_unit: UnitValue
) -> MetricResult:
    unit = UnitValue(None, "%", 0)
    if numerator is None or denominator is None:
        return MetricResult(None, 0, 1, unit)
    den = _canonical(denominator, denominator_unit)
    if den == 0:
        return MetricResult(None, 2, 0, unit, issue_code="ZERO_DENOMINATOR")
    num = _canonical(numerator, numerator_unit)
    result = safe_divide(num, den)
    if result is None:
        return MetricResult(None, 2, 0, unit, issue_code="ZERO_DENOMINATOR")
    return MetricResult(result * Decimal(100), 2, 0, unit)


def metric_ratio(numerator: Decimal | None, denominator: Decimal | None, unit_a: UnitValue, unit_b: UnitValue) -> MetricResult:
    out_unit = UnitValue(None, None, 0)
    if numerator is None or denominator is None:
        return MetricResult(None, 0, 1, out_unit)
    if not group_compatible(unit_a, unit_b):
        raise ValueError("ratio requires compatible dimension and currency")
    den = _canonical(denominator, unit_b)
    if den == 0:
        return MetricResult(None, 2, 0, out_unit, issue_code="ZERO_DENOMINATOR")
    num = _canonical(numerator, unit_a)
    result = safe_divide(num, den)
    if result is None:
        return MetricResult(None, 2, 0, out_unit, issue_code="ZERO_DENOMINATOR")
    return MetricResult(result, 2, 0, out_unit)


METRIC_REGISTRY: dict[tuple[str, int], Callable] = {
    ("count", 1): metric_count,
    ("sum", 1): metric_sum,
    ("mean", 1): metric_mean,
    ("min", 1): metric_min,
    ("max", 1): metric_max,
    ("change_absolute", 1): metric_change_absolute,
    ("change_percent", 1): metric_change_percent,
    ("margin_percent", 1): metric_margin_percent,
    ("ratio", 1): metric_ratio,
}


def get_metric(metric_id: str, version: int = 1) -> Callable:
    key = (metric_id, version)
    if key not in METRIC_REGISTRY:
        raise KeyError(f"unknown metric {metric_id} v{version}")
    return METRIC_REGISTRY[key]
