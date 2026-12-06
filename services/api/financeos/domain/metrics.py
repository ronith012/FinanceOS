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

from .decimal_rules import decimal_context, safe_divide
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


def metric_count(values: list[tuple[Decimal | None, UnitValue]]) -> MetricResult:
    valid = [v for v, _ in values if v is not None]
    return MetricResult(Decimal(len(valid)), len(valid), len(values) - len(valid), UnitValue(None, None, 0))


def metric_sum(values: list[tuple[Decimal | None, UnitValue]]) -> MetricResult:
    unit = _require_compatible(values)
    valid = [v for v, _ in values if v is not None]
    missing = len(values) - len(valid)
    if not valid:
        return MetricResult(None, 0, missing, unit)
    with localcontext(decimal_context()):
        total = sum(valid, start=Decimal(0))
    return MetricResult(total, len(valid), missing, unit)


def metric_mean(values: list[tuple[Decimal | None, UnitValue]]) -> MetricResult:
    unit = _require_compatible(values)
    valid = [v for v, _ in values if v is not None]
    missing = len(values) - len(valid)
    if not valid:
        return MetricResult(None, 0, missing, unit)
    total = sum(valid, start=Decimal(0))
    mean = safe_divide(total, Decimal(len(valid)))
    return MetricResult(mean, len(valid), missing, unit)


def metric_min(values: list[tuple[Decimal | None, UnitValue]]) -> MetricResult:
    unit = _require_compatible(values)
    valid = [v for v, _ in values if v is not None]
    missing = len(values) - len(valid)
    if not valid:
        return MetricResult(None, 0, missing, unit)
    return MetricResult(min(valid), len(valid), missing, unit)


def metric_max(values: list[tuple[Decimal | None, UnitValue]]) -> MetricResult:
    unit = _require_compatible(values)
    valid = [v for v, _ in values if v is not None]
    missing = len(values) - len(valid)
    if not valid:
        return MetricResult(None, 0, missing, unit)
    return MetricResult(max(valid), len(valid), missing, unit)


def metric_change_absolute(current: Decimal | None, previous: Decimal | None, unit: UnitValue) -> MetricResult:
    if current is None or previous is None:
        return MetricResult(None, 0 if previous is None else 1, 1 if previous is None else 0, unit)
    return MetricResult(current - previous, 2, 0, unit)


def metric_change_percent(current: Decimal | None, previous: Decimal | None, unit: UnitValue) -> MetricResult:
    if current is None or previous is None:
        return MetricResult(None, 0, 1, UnitValue(None, "%", 0))
    if previous == 0:
        return MetricResult(None, 2, 0, UnitValue(None, "%", 0), issue_code="ZERO_DENOMINATOR")
    pct = safe_divide((current - previous), abs(previous))
    if pct is None:
        return MetricResult(None, 2, 0, UnitValue(None, "%", 0), issue_code="ZERO_DENOMINATOR")
    return MetricResult(pct * Decimal(100), 2, 0, UnitValue(None, "%", 0))


def metric_margin_percent(numerator: Decimal | None, denominator: Decimal | None, currency_code: str | None) -> MetricResult:
    unit = UnitValue(None, "%", 0)
    if numerator is None or denominator is None:
        return MetricResult(None, 0, 1, unit)
    if denominator == 0:
        return MetricResult(None, 2, 0, unit, issue_code="ZERO_DENOMINATOR")
    result = safe_divide(numerator, denominator)
    if result is None:
        return MetricResult(None, 2, 0, unit, issue_code="ZERO_DENOMINATOR")
    return MetricResult(result * Decimal(100), 2, 0, unit)


def metric_ratio(numerator: Decimal | None, denominator: Decimal | None, unit_a: UnitValue, unit_b: UnitValue) -> MetricResult:
    out_unit = UnitValue(None, None, 0)
    if numerator is None or denominator is None:
        return MetricResult(None, 0, 1, out_unit)
    if not group_compatible(unit_a, unit_b):
        raise ValueError("ratio requires compatible dimension and currency")
    if denominator == 0:
        return MetricResult(None, 2, 0, out_unit, issue_code="ZERO_DENOMINATOR")
    result = safe_divide(numerator, denominator)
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
