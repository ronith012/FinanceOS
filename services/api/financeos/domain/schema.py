"""Shared domain dataclasses for field mappings, issues, and normalized values."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

SemanticType = Literal[
    "text", "integer", "decimal", "date", "datetime", "boolean",
    "currency_amount", "percentage", "quantity",
]

Severity = Literal["error", "warning", "info"]


@dataclass
class FieldMapping:
    source_name: str
    display_name: str
    semantic_type: SemanticType
    unit_code: str | None = None
    currency_code: str | None = None
    scale_power10: int = 0
    nullable: bool = True
    required: bool = False
    date_format: str | None = None
    missing_tokens: tuple[str, ...] = ()


@dataclass
class ValidationIssue:
    code: str
    severity: Severity
    message: str
    record_number: int | None = None
    field_name: str | None = None
    raw_value: str | None = None
    details: dict = field(default_factory=dict)


@dataclass
class NormalizedField:
    value_kind: Literal["null", "text", "integer", "decimal", "date", "datetime", "boolean"]
    value_text: str | None
    unit_code: str | None
    currency_code: str | None
    scale_power10: int
    status: Literal["valid", "missing", "invalid"]
