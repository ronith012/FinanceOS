"""Analysis run execution and persistence (FOS-023..026).

Reads normalized rows only, verifies compatible unit/currency, executes a
registered deterministic metric, and stores result + full lineage within
one transaction (02-architecture.md #4 step 5). This slice wires the
aggregate metrics (count/sum/mean/min/max); period-over-period metrics are
implemented and unit-tested in financeos.domain.metrics but not yet wired
to this endpoint — see docs/backlog status.
"""
from __future__ import annotations

import json
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.engine import Engine

from ..domain.decimal_rules import canonical_decimal_str
from ..domain.metrics import METRIC_ENGINE_VERSION, get_metric
from ..domain.units import UnitValue
from ..errors import NotFoundError, UnitMismatchError, ValidationErrorApp
from ..ids import new_id, utc_now_iso
from ..persistence.schema import (
    analysis_run,
    dataset_field,
    derived_value,
    lineage_edge,
    normalized_value,
)

AGGREGATE_METRICS = {"count", "sum", "mean", "min", "max"}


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
        value_field_id: str,
        group_by_field_ids: list[str] | None = None,
        metric_version: int = 1,
    ) -> dict:
        if metric_id not in AGGREGATE_METRICS:
            raise ValidationErrorApp(f"metric '{metric_id}' is not wired for direct dataset analysis runs yet")
        metric_fn = get_metric(metric_id, metric_version)
        group_by_field_ids = group_by_field_ids or []

        with self.engine.connect() as conn:
            value_field = conn.execute(
                select(dataset_field).where(dataset_field.c.id == value_field_id)
            ).mappings().first()
            if value_field is None:
                raise NotFoundError(f"field '{value_field_id}' not found")

            rows = conn.execute(
                select(normalized_value, dataset_field.c.display_name).join(
                    dataset_field, normalized_value.c.field_id == dataset_field.c.id
                ).where(normalized_value.c.field_id == value_field_id)
            ).mappings().all()

            group_values: dict[str, dict[str, str]] = {}
            if group_by_field_ids:
                for gfid in group_by_field_ids:
                    g_rows = conn.execute(
                        select(normalized_value).where(normalized_value.c.field_id == gfid)
                    ).mappings().all()
                    for g in g_rows:
                        group_values.setdefault(g["record_id"], {})[gfid] = g["value_text"] or "∅"

        groups: dict[str, list[tuple[Decimal | None, UnitValue, str]]] = {}
        for row in rows:
            if group_by_field_ids:
                key_parts = [group_values.get(row["record_id"], {}).get(g, "∅") for g in group_by_field_ids]
                key = "|".join(key_parts)
            else:
                key = "all"
            dec = Decimal(row["value_text"]) if row["status"] == "valid" and row["value_text"] is not None else None
            unit = UnitValue(row["unit_code"], row["currency_code"], row["scale_power10"] or 0)
            groups.setdefault(key, []).append((dec, unit, row["record_id"]))

        now = utc_now_iso()
        run_id = new_id()
        results = []
        with self.engine.begin() as conn:
            conn.execute(
                analysis_run.insert().values(
                    id=run_id,
                    workspace_id=workspace_id,
                    metric_id=metric_id,
                    metric_version=metric_version,
                    parameters_json=json.dumps({"value_field_id": value_field_id}),
                    scope_json=json.dumps({"group_by_field_ids": group_by_field_ids}),
                    status="complete",
                    started_at=now,
                    completed_at=utc_now_iso(),
                    engine_version=METRIC_ENGINE_VERSION,
                )
            )
            for ordinal, (group_key, entries) in enumerate(sorted(groups.items()), start=1):
                try:
                    result = metric_fn([(v, u) for v, u, _ in entries])
                except ValueError as exc:
                    raise UnitMismatchError(str(exc)) from exc

                value_id = new_id()
                conn.execute(
                    derived_value.insert().values(
                        id=value_id,
                        analysis_run_id=run_id,
                        field_id=value_field_id,
                        ordinal=ordinal,
                        dimension_key_json=json.dumps({"group_key": group_key}),
                        value_text=canonical_decimal_str(result.value) if result.value is not None else None,
                        value_kind="decimal" if result.value is not None else "null",
                        unit_code=result.unit.unit_code,
                        currency_code=result.unit.currency_code,
                        scale_power10=result.unit.scale_power10,
                    )
                )
                for _, _, record_id in entries:
                    conn.execute(
                        lineage_edge.insert().values(
                            derived_value_id=value_id,
                            record_id=record_id,
                            field_id=value_field_id,
                            role="input",
                        )
                    )
                results.append(
                    {
                        "dimension_key": group_key,
                        "value": canonical_decimal_str(result.value) if result.value is not None else None,
                        "unit_code": result.unit.unit_code,
                        "currency_code": result.unit.currency_code,
                        "valid_count": result.valid_count,
                        "missing_count": result.missing_count,
                        "source_row_count": len(entries),
                        "issue_code": result.issue_code,
                    }
                )

        return {
            "run_id": run_id,
            "metric_id": metric_id,
            "metric_version": metric_version,
            "engine_version": METRIC_ENGINE_VERSION,
            "status": "complete",
            "results": results,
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
