"""Context builder: data minimization, citation candidates, and the
context hash that binds a consent to an exact provider/scope/context
(FOS-031, 02-architecture.md, 04-api-contracts.md #6).

The hash is computed over provider/model/question/dataset scope/assembled
context text, so any change to any of these invalidates a previously
granted consent ("Any context/question change invalidates it").
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.engine import Engine

from ..errors import NotFoundError
from ..persistence.schema import dataset, dataset_field, dataset_record, normalized_value

MAX_CONTEXT_TOKENS = 32000  # 04-api-contracts.md #7 default max
MAX_RECORDS_PER_DATASET = 25
PREVIEW_CHARS = 1500


@dataclass
class Citation:
    citation_id: str
    dataset_id: str | None
    dataset_name: str | None
    source_file_name: str | None
    record_id: str | None
    source_record_locator: str | None
    field_name: str | None
    derived_value_id: str | None
    excerpt: str | None

    def to_dict(self) -> dict:
        return {
            "citation_id": self.citation_id,
            "dataset_id": self.dataset_id,
            "dataset_name": self.dataset_name,
            "source_file_name": self.source_file_name,
            "record_id": self.record_id,
            "source_record_locator": self.source_record_locator,
            "field_name": self.field_name,
            "derived_value_id": self.derived_value_id,
            "excerpt": self.excerpt,
        }


class ContextBuilder:
    def __init__(self, engine: Engine):
        self.engine = engine

    def build(
        self,
        workspace_id: str,
        question: str,
        dataset_ids: list[str],
        provider_id: str,
        model_id: str,
    ) -> dict:
        citations: list[Citation] = []
        lines: list[str] = []
        with self.engine.connect() as conn:
            for dataset_id in dataset_ids:
                ds = conn.execute(
                    select(dataset).where(dataset.c.id == dataset_id, dataset.c.workspace_id == workspace_id)
                ).mappings().first()
                if ds is None:
                    raise NotFoundError(f"dataset '{dataset_id}' not found in workspace '{workspace_id}'")
                fields = conn.execute(
                    select(dataset_field).where(dataset_field.c.dataset_id == dataset_id)
                ).mappings().all()
                field_by_id = {f["id"]: f for f in fields}
                records = (
                    conn.execute(
                        select(dataset_record)
                        .where(dataset_record.c.dataset_id == dataset_id, dataset_record.c.accepted == 1)
                        .order_by(dataset_record.c.source_record_number)
                        .limit(MAX_RECORDS_PER_DATASET)
                    )
                    .mappings()
                    .all()
                )
                for rec in records:
                    values = (
                        conn.execute(select(normalized_value).where(normalized_value.c.record_id == rec["id"]))
                        .mappings()
                        .all()
                    )
                    for v in values:
                        if v["status"] != "valid" or v["value_text"] is None:
                            continue
                        f = field_by_id.get(v["field_id"])
                        if f is None:
                            continue
                        cid = f"c{len(citations) + 1}"
                        unit = v["currency_code"] or v["unit_code"] or ""
                        excerpt = f"{f['display_name']}={v['value_text']}{(' ' + unit) if unit else ''}"
                        citations.append(
                            Citation(
                                citation_id=cid,
                                dataset_id=dataset_id,
                                dataset_name=ds["name"],
                                source_file_name=None,
                                record_id=rec["id"],
                                source_record_locator=rec["source_record_locator"],
                                field_name=f["display_name"],
                                derived_value_id=None,
                                excerpt=excerpt,
                            )
                        )
                        lines.append(f"[{cid}] dataset={ds['name']} record={rec['source_record_locator']} {excerpt}")

        context_text, citations = _fit_to_budget(lines, citations)
        estimated_tokens = max(1, len(context_text) // 4)
        redacted_preview = (
            context_text
            if len(context_text) <= PREVIEW_CHARS
            else context_text[:PREVIEW_CHARS] + f"\n... ({len(citations)} citations total, preview truncated)"
        )
        context_hash = _compute_context_hash(provider_id, model_id, question, dataset_ids, context_text)

        return {
            "context_text": context_text,
            "citations": citations,
            "estimated_tokens": estimated_tokens,
            "redacted_preview": redacted_preview,
            "context_hash": context_hash,
            "data_scope": {"dataset_ids": sorted(dataset_ids)},
        }


def _fit_to_budget(lines: list[str], citations: list[Citation]) -> tuple[str, list[Citation]]:
    max_chars = MAX_CONTEXT_TOKENS * 4
    text = "\n".join(lines)
    if len(text) <= max_chars:
        return text, citations
    kept_lines: list[str] = []
    kept_citations: list[Citation] = []
    total = 0
    for line, citation in zip(lines, citations):
        if total + len(line) + 1 > max_chars:
            break
        kept_lines.append(line)
        kept_citations.append(citation)
        total += len(line) + 1
    return "\n".join(kept_lines), kept_citations


def _compute_context_hash(
    provider_id: str, model_id: str, question: str, dataset_ids: list[str], context_text: str
) -> str:
    payload = {
        "provider_id": provider_id,
        "model_id": model_id,
        "question": question,
        "dataset_ids": sorted(dataset_ids),
        "context_text": context_text,
    }
    canonical = json.dumps(payload, sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
