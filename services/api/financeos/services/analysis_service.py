"""Analysis run execution and persistence (FOS-023..026).

Reads normalized rows only, verifies compatible unit/currency, executes a
registered deterministic metric, and stores result + full lineage within
one transaction (02-architecture.md #4 step 5).

Three metric shapes are wired here, per 05-data-rules.md #5:
- Aggregate (`count`/`sum`/`mean`/`min`/`max`): one value field, reduced
  per group.
- Period-over-period (`change_absolute`/`change_percent`): one value field
  plus a period field; computed between chronologically adjacent periods
  within each group. A group/period combination with more than one row is
  rejected rather than picking an arbitrary one (05-data-rules.md #5).
- Row-level ratio (`margin_percent`/`ratio`): a numerator field and a
  denominator field read from the same record; `group_by_field_ids` only
  labels results, it does not reduce rows.
"""
from __future__ import annotations

import json
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.engine import Connection, Engine

from ..domain.decimal_rules import canonical_decimal_str
from ..domain.metrics import METRIC_ENGINE_VERSION, MetricResult, get_metric
from ..domain.units import UnitValue, group_compatible
from ..errors import (
    CurrencyMismatchError,
    NotFoundError,
    UnitMismatchError,
    ValidationErrorApp,
)
from ..ids import new_id, utc_now_iso
from ..persistence.schema import (
    analysis_run,
    dataset_field,
    derived_value,
    lineage_edge,
    normalized_value,
)

AGGREGATE_METRICS = {"count", "sum", "mean", "min", "max"}
PERIOD_METRICS = {"change_absolute", "change_percent"}
ROW_RATIO_METRICS = {"margin_percent", "ratio"}


def _load_field_rows(conn: Connection, field_id: str) -> dict[str, dict]:
    rows = conn.execute(
        select(normalized_value).where(normalized_value.c.field_id == field_id)
    ).mappings().all()
    return {row["record_id"]: dict(row) for row in rows}


def _as_value_and_unit(row: dict | None) -> tuple[Decimal | None, UnitValue]:
    if row is None:
        return None, UnitValue(None, None, 0)
    dec = Decimal(row["value_text"]) if row["status"] == "valid" and row["value_text"] is not None else None
    unit = UnitValue(row["unit_code"], row["currency_code"], row["scale_power10"] or 0)
    return dec, unit


def _load_group_values(conn: Connection, group_by_field_ids: list[str]) -> dict[str, dict[str, str]]:
    group_values: dict[str, dict[str, str]] = {}
    for gfid in group_by_field_ids:
        for g in conn.execute(
            select(normalized_value).where(normalized_value.c.field_id == gfid)
        ).mappings().all():
            group_values.setdefault(g["record_id"], {})[gfid] = g["value_text"] or "∅"
    return group_values


def _group_key(record_id: str, group_values: dict[str, dict[str, str]], group_by_field_ids: list[str]) -> str:
    if not group_by_field_ids:
        return "all"
    return "|".join(group_values.get(record_id, {}).get(g, "∅") for g in group_by_field_ids)


class AnalysisService:
    def __init__(self, engine: Engine):
        self.engine = engine

    def list_metrics(self) -> list[dict]:
        return [
            {"metric_id": "count", "version": 1, "formula": "count of valid records"},
            {"metric_id": "sum", "version": 1, "formula": "sum(x)"},
            {"metric_id": "mean", "version": 1, "formula": "sum(x) / n"},
            {"metric_id": "min", "version": 1, "formula": "min(x)"},
            {"metric_id": "max", "version": 1, "formula": "max(x)"},
            {"metric_id": "change_absolute", "version": 1, "formula": "x[t] - x[t-1]"},
            {"metric_id": "change_percent", "version": 1, "formula": "(x[t]-x[t-1])/abs(x[t-1]) * 100"},
            {"metric_id": "margin_percent", "version": 1, "formula": "numerator/denominator * 100"},
            {"metric_id": "ratio", "version": 1, "formula": "numerator/denominator"},
        ]

    def run(
        self,
        workspace_id: str,
        metric_id: str,
        value_field_id: str | None = None,
        group_by_field_ids: list[str] | None = None,
        metric_version: int = 1,
        period_field_id: str | None = None,
        numerator_field_id: str | None = None,
        denominator_field_id: str | None = None,
    ) -> dict:
        group_by_field_ids = group_by_field_ids or []
        metric_fn = get_metric(metric_id, metric_version)

        if metric_id in AGGREGATE_METRICS:
            if not value_field_id:
                raise ValidationErrorApp(f"metric '{metric_id}' requires value_field_id")
            parameters = {"value_field_id": value_field_id}
            output_field_id = value_field_id
            results, db_writes = self._run_aggregate(metric_fn, value_field_id, group_by_field_ids)
        elif metric_id in PERIOD_METRICS:
            if not value_field_id or not period_field_id:
                raise ValidationErrorApp(f"metric '{metric_id}' requires value_field_id and period_field_id")
            parameters = {"value_field_id": value_field_id, "period_field_id": period_field_id}
            output_field_id = value_field_id
            results, db_writes = self._run_period(metric_fn, value_field_id, period_field_id, group_by_field_ids)
        elif metric_id in ROW_RATIO_METRICS:
            if not numerator_field_id or not denominator_field_id:
                raise ValidationErrorApp(f"metric '{metric_id}' requires numerator_field_id and denominator_field_id")
            parameters = {"numerator_field_id": numerator_field_id, "denominator_field_id": denominator_field_id}
            output_field_id = numerator_field_id
            results, db_writes = self._run_row_ratio(
                metric_id, metric_fn, numerator_field_id, denominator_field_id, group_by_field_ids
            )
        else:
            raise ValidationErrorApp(f"metric '{metric_id}' is not wired for analysis runs")

        now = utc_now_iso()
        run_id = new_id()
        with self.engine.begin() as conn:
            conn.execute(
                analysis_run.insert().values(
                    id=run_id,
                    workspace_id=workspace_id,
                    metric_id=metric_id,
                    metric_version=metric_version,
                    parameters_json=json.dumps(parameters),
                    scope_json=json.dumps({"group_by_field_ids": group_by_field_ids}),
                    status="complete",
                    started_at=now,
                    completed_at=utc_now_iso(),
                    engine_version=METRIC_ENGINE_VERSION,
                )
            )
            for ordinal, write in enumerate(db_writes, start=1):
                result: MetricResult = write["result"]
                value_id = new_id()
                conn.execute(
                    derived_value.insert().values(
                        id=value_id,
                        analysis_run_id=run_id,
                        field_id=output_field_id,
                        ordinal=ordinal,
                        dimension_key_json=json.dumps({"group_key": write["dimension_key"]}),
                        value_text=canonical_decimal_str(result.value) if result.value is not None else None,
                        value_kind="decimal" if result.value is not None else "null",
                        unit_code=result.unit.unit_code,
                        currency_code=result.unit.currency_code,
                        scale_power10=result.unit.scale_power10,
                    )
                )
                for record_id, field_id, role in write["lineage"]:
                    conn.execute(
                        lineage_edge.insert().values(
                            derived_value_id=value_id,
                            record_id=record_id,
                            field_id=field_id,
                            role=role,
                        )
                    )

        return {
            "run_id": run_id,
            "metric_id": metric_id,
            "metric_version": metric_version,
            "engine_version": METRIC_ENGINE_VERSION,
            "status": "complete",
            "results": results,
        }

    def _run_aggregate(
        self, metric_fn, value_field_id: str, group_by_field_ids: list[str]
    ) -> tuple[list[dict], list[dict]]:
        with self.engine.connect() as conn:
            value_field = conn.execute(
                select(dataset_field).where(dataset_field.c.id == value_field_id)
            ).mappings().first()
            if value_field is None:
                raise NotFoundError(f"field '{value_field_id}' not found")
            value_rows = _load_field_rows(conn, value_field_id)
            group_values = _load_group_values(conn, group_by_field_ids)

        groups: dict[str, list[tuple[Decimal | None, UnitValue, str]]] = {}
        for record_id, row in value_rows.items():
            key = _group_key(record_id, group_values, group_by_field_ids)
            dec, unit = _as_value_and_unit(row)
            groups.setdefault(key, []).append((dec, unit, record_id))

        results: list[dict] = []
        db_writes: list[dict] = []
        for group_key, entries in sorted(groups.items()):
            try:
                result = metric_fn([(v, u) for v, u, _ in entries])
            except ValueError as exc:
                raise UnitMismatchError(str(exc)) from exc
            results.append(self._result_dict(group_key, result, len(entries)))
            db_writes.append(
                {
                    "dimension_key": group_key,
                    "result": result,
                    "lineage": [(record_id, value_field_id, "input") for _, _, record_id in entries],
                }
            )
        return results, db_writes

    def _run_period(
        self, metric_fn, value_field_id: str, period_field_id: str, group_by_field_ids: list[str]
    ) -> tuple[list[dict], list[dict]]:
        with self.engine.connect() as conn:
            for fid in (value_field_id, period_field_id):
                if conn.execute(select(dataset_field).where(dataset_field.c.id == fid)).mappings().first() is None:
                    raise NotFoundError(f"field '{fid}' not found")
            value_rows = _load_field_rows(conn, value_field_id)
            period_rows = _load_field_rows(conn, period_field_id)
            group_values = _load_group_values(conn, group_by_field_ids)

        groups: dict[str, list[tuple[str, str, Decimal | None, UnitValue]]] = {}
        for record_id, value_row in value_rows.items():
            period_row = period_rows.get(record_id)
            if period_row is None or period_row["status"] != "valid" or period_row["value_text"] is None:
                continue
            key = _group_key(record_id, group_values, group_by_field_ids)
            dec, unit = _as_value_and_unit(value_row)
            groups.setdefault(key, []).append((period_row["value_text"], record_id, dec, unit))

        results: list[dict] = []
        db_writes: list[dict] = []
        for group_key, entries in sorted(groups.items()):
            periods_seen = [e[0] for e in entries]
            duplicates = {p for p in periods_seen if periods_seen.count(p) > 1}
            if duplicates:
                raise ValidationErrorApp(
                    f"group '{group_key}' has more than one record for period(s) "
                    f"{sorted(duplicates)}; aggregate to one value per group/period "
                    "before computing period-over-period change"
                )
            ordered = sorted(entries, key=lambda e: e[0])

            previous: tuple[str, str, Decimal | None, UnitValue] | None = None
            for period_text, record_id, dec, unit in ordered:
                prev_dec = previous[2] if previous else None
                prev_unit = previous[3] if previous else None
                if prev_unit is not None and dec is not None and prev_dec is not None:
                    if not group_compatible(unit, prev_unit):
                        raise UnitMismatchError(
                            f"group '{group_key}' period '{period_text}' has units/currency "
                            "incompatible with the prior period"
                        )
                result = metric_fn(dec, prev_dec, unit)
                dimension_key = f"{group_key}|period={period_text}"
                lineage = [(record_id, value_field_id, "current")]
                if previous is not None:
                    lineage.append((previous[1], value_field_id, "previous"))
                results.append(self._result_dict(dimension_key, result, 2 if previous else 1))
                db_writes.append({"dimension_key": dimension_key, "result": result, "lineage": lineage})
                previous = (period_text, record_id, dec, unit)
        return results, db_writes

    def _run_row_ratio(
        self,
        metric_id: str,
        metric_fn,
        numerator_field_id: str,
        denominator_field_id: str,
        group_by_field_ids: list[str],
    ) -> tuple[list[dict], list[dict]]:
        with self.engine.connect() as conn:
            for fid in (numerator_field_id, denominator_field_id):
                if conn.execute(select(dataset_field).where(dataset_field.c.id == fid)).mappings().first() is None:
                    raise NotFoundError(f"field '{fid}' not found")
            num_rows = _load_field_rows(conn, numerator_field_id)
            den_rows = _load_field_rows(conn, denominator_field_id)
            group_values = _load_group_values(conn, group_by_field_ids)

        results: list[dict] = []
        db_writes: list[dict] = []
        record_ids = sorted(set(num_rows) | set(den_rows))
        for record_id in record_ids:
            num_dec, num_unit = _as_value_and_unit(num_rows.get(record_id))
            den_dec, den_unit = _as_value_and_unit(den_rows.get(record_id))
            group_key = _group_key(record_id, group_values, group_by_field_ids)

            if num_dec is not None and den_dec is not None and not group_compatible(num_unit, den_unit):
                if num_unit.currency_code != den_unit.currency_code:
                    raise CurrencyMismatchError(
                        f"record '{record_id}': numerator currency "
                        f"'{num_unit.currency_code}' does not match denominator currency "
                        f"'{den_unit.currency_code}'"
                    )
                raise UnitMismatchError(
                    f"record '{record_id}': numerator and denominator units are incompatible"
                )
            if (
                num_dec is not None
                and den_dec is not None
                and num_unit.scale_power10 != den_unit.scale_power10
            ):
                raise ValidationErrorApp(
                    f"record '{record_id}': numerator and denominator have incompatible display "
                    "scale; rescale to a common scale before computing margin/ratio"
                )

            try:
                if metric_id == "margin_percent":
                    result = metric_fn(num_dec, den_dec, num_unit.currency_code or den_unit.currency_code)
                else:
                    result = metric_fn(num_dec, den_dec, num_unit, den_unit)
            except ValueError as exc:
                raise UnitMismatchError(str(exc)) from exc

            dimension_key = f"{group_key}|record={record_id}"
            lineage = [
                (record_id, numerator_field_id, "numerator"),
                (record_id, denominator_field_id, "denominator"),
            ]
            results.append(self._result_dict(dimension_key, result, 2))
            db_writes.append({"dimension_key": dimension_key, "result": result, "lineage": lineage})
        return results, db_writes

    @staticmethod
    def _result_dict(dimension_key: str, result, source_row_count: int) -> dict:
        return {
            "dimension_key": dimension_key,
            "value": canonical_decimal_str(result.value) if result.value is not None else None,
            "unit_code": result.unit.unit_code,
            "currency_code": result.unit.currency_code,
            "valid_count": result.valid_count,
            "missing_count": result.missing_count,
            "source_row_count": source_row_count,
            "issue_code": result.issue_code,
        }

    def get(self, run_id: str) -> dict:
        with self.engine.connect() as conn:
            run = conn.execute(select(analysis_run).where(analysis_run.c.id == run_id)).mappings().first()
            if run is None:
                raise NotFoundError(f"analysis run '{run_id}' not found")
            values = conn.execute(
                select(derived_value).where(derived_value.c.analysis_run_id == run_id).order_by(derived_value.c.ordinal)
            ).mappings().all()
        return {
            **dict(run),
            "results": [dict(v) for v in values],
        }
