"""Dataset browsing, schema summary, and provenance resolution (FOS-018/019)."""
from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.engine import Engine

from ..errors import NotFoundError
from ..persistence.schema import (
    dataset,
    dataset_field,
    dataset_record,
    normalized_value,
    raw_value,
    source_file,
    validation_issue,
    workspace,
)


class DatasetService:
    def __init__(self, engine: Engine):
        self.engine = engine

    def list_for_workspace(self, workspace_id: str) -> list[dict]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(dataset).where(dataset.c.workspace_id == workspace_id)).mappings().all()
        return [dict(r) for r in rows]

    def get(self, dataset_id: str) -> dict:
        with self.engine.connect() as conn:
            ds = conn.execute(select(dataset).where(dataset.c.id == dataset_id)).mappings().first()
            if ds is None:
                raise NotFoundError(f"dataset '{dataset_id}' not found")
            fields = conn.execute(
                select(dataset_field).where(dataset_field.c.dataset_id == dataset_id).order_by(dataset_field.c.ordinal)
            ).mappings().all()
            issues = conn.execute(
                select(validation_issue).where(validation_issue.c.dataset_id == dataset_id)
            ).mappings().all()
        return {
            **dict(ds),
            "fields": [dict(f) for f in fields],
            "issue_count": len(issues),
            "issues_by_code": _group_by_code(issues),
        }

    def records(self, dataset_id: str, limit: int = 100, offset: int = 0, accepted_only: bool = True) -> dict:
        with self.engine.connect() as conn:
            exists = conn.execute(select(dataset.c.id).where(dataset.c.id == dataset_id)).first()
            if exists is None:
                raise NotFoundError(f"dataset '{dataset_id}' not found")
            query = select(dataset_record).where(dataset_record.c.dataset_id == dataset_id)
            if accepted_only:
                query = query.where(dataset_record.c.accepted == 1)
            query = query.order_by(dataset_record.c.source_record_number).limit(limit).offset(offset)
            records = conn.execute(query).mappings().all()
            fields = conn.execute(
                select(dataset_field).where(dataset_field.c.dataset_id == dataset_id)
            ).mappings().all()
            field_by_id = {f["id"]: dict(f) for f in fields}

            items = []
            for r in records:
                normalized = conn.execute(
                    select(normalized_value).where(normalized_value.c.record_id == r["id"])
                ).mappings().all()
                values = {}
                for nv in normalized:
                    field = field_by_id.get(nv["field_id"], {})
                    values[field.get("display_name", nv["field_id"])] = {
                        "value": nv["value_text"],
                        "kind": nv["value_kind"],
                        "unit_code": nv["unit_code"],
                        "currency_code": nv["currency_code"],
                        "scale_power10": nv["scale_power10"],
                        "status": nv["status"],
                    }
                items.append(
                    {
                        "record_id": r["id"],
                        "source_record_locator": r["source_record_locator"],
                        "source_record_number": r["source_record_number"],
                        "accepted": bool(r["accepted"]),
                        "values": values,
                    }
                )
        return {"items": items, "next_cursor": None if len(items) < limit else str(offset + limit)}

    def record_provenance(self, record_id: str) -> dict:
        with self.engine.connect() as conn:
            record = conn.execute(select(dataset_record).where(dataset_record.c.id == record_id)).mappings().first()
            if record is None:
                raise NotFoundError(f"record '{record_id}' not found")
            src = conn.execute(select(source_file).where(source_file.c.id == record["source_file_id"])).mappings().first()
            raws = conn.execute(select(raw_value).where(raw_value.c.record_id == record_id)).mappings().all()
            fields = conn.execute(
                select(dataset_field).where(dataset_field.c.dataset_id == record["dataset_id"])
            ).mappings().all()
            field_by_id = {f["id"]: dict(f) for f in fields}
        return {
            "record_id": record_id,
            "source_record_locator": record["source_record_locator"],
            "source_file": dict(src) if src else None,
            "raw_record": json.loads(record["raw_record_json"]),
            "raw_values": [
                {
                    "field_name": field_by_id.get(rv["field_id"], {}).get("display_name"),
                    "raw_text": rv["raw_text"],
                }
                for rv in raws
            ],
        }


def _group_by_code(issues) -> dict[str, int]:
    out: dict[str, int] = {}
    for i in issues:
        out[i["code"]] = out.get(i["code"], 0) + 1
    return out
