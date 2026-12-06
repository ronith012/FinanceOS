"""Normalizer.normalize(raw_record, field_mappings, policy_version) -> normalized
values. Pure function (02-architecture.md #5). Missing data is never coerced
to zero or any other sentinel (05-data-rules.md #4)."""
from __future__ import annotations

from .dates import DateParseError, parse_iso_date, parse_utc_datetime
from .decimal_rules import DecimalParseError, canonical_decimal_str, parse_decimal, parse_integer
from .schema import FieldMapping, NormalizedField, ValidationIssue

NORMALIZATION_VERSION = "norm-v1"

DEFAULT_MISSING_TOKENS: tuple[str, ...] = ("",)


def _is_missing(raw_value: str, mapping: FieldMapping) -> bool:
    tokens = mapping.missing_tokens or DEFAULT_MISSING_TOKENS
    return raw_value in tokens


def normalize_field(
    raw_value: str,
    mapping: FieldMapping,
    *,
    record_number: int,
) -> tuple[NormalizedField, ValidationIssue | None]:
    if _is_missing(raw_value, mapping):
        if mapping.required:
            issue = ValidationIssue(
                code="REQUIRED_MISSING",
                severity="error",
                message=f"required field '{mapping.display_name}' is missing",
                record_number=record_number,
                field_name=mapping.display_name,
                raw_value=raw_value,
            )
            return NormalizedField("null", None, mapping.unit_code, mapping.currency_code, mapping.scale_power10, "missing"), issue
        return NormalizedField("null", None, mapping.unit_code, mapping.currency_code, mapping.scale_power10, "missing"), None

    try:
        if mapping.semantic_type == "text":
            return NormalizedField("text", raw_value, None, None, 0, "valid"), None

        if mapping.semantic_type == "integer":
            value = parse_integer(raw_value)
            return NormalizedField("integer", str(value), mapping.unit_code, mapping.currency_code, 0, "valid"), None

        if mapping.semantic_type == "boolean":
            token = raw_value.strip().lower()
            true_tokens = {"true", "yes", "1"}
            false_tokens = {"false", "no", "0"}
            if token in true_tokens:
                return NormalizedField("boolean", "true", None, None, 0, "valid"), None
            if token in false_tokens:
                return NormalizedField("boolean", "false", None, None, 0, "valid"), None
            raise ValueError(f"'{raw_value}' is not a recognized boolean token")

        if mapping.semantic_type == "date":
            d = parse_iso_date(raw_value, mapping.date_format)
            return NormalizedField("date", d.isoformat(), None, None, 0, "valid"), None

        if mapping.semantic_type == "datetime":
            dt = parse_utc_datetime(raw_value, assume_timezone="UTC")
            return NormalizedField("datetime", dt.isoformat().replace("+00:00", "Z"), None, None, 0, "valid"), None

        if mapping.semantic_type in ("decimal", "currency_amount", "percentage", "quantity"):
            if mapping.semantic_type == "currency_amount" and mapping.currency_code is None:
                issue = ValidationIssue(
                    code="CURRENCY_MISSING",
                    severity="error",
                    message=f"currency_amount field '{mapping.display_name}' requires an explicit currency_code",
                    record_number=record_number,
                    field_name=mapping.display_name,
                    raw_value=raw_value,
                )
                return NormalizedField("null", None, None, None, 0, "invalid"), issue
            if mapping.semantic_type == "quantity" and mapping.unit_code is None:
                issue = ValidationIssue(
                    code="UNIT_MISSING",
                    severity="warning",
                    message=f"quantity field '{mapping.display_name}' has no explicit unit_code",
                    record_number=record_number,
                    field_name=mapping.display_name,
                    raw_value=raw_value,
                )
                dec = parse_decimal(raw_value)
                return NormalizedField(
                    "decimal", canonical_decimal_str(dec), None, None, mapping.scale_power10, "valid"
                ), issue
            dec = parse_decimal(raw_value)
            return NormalizedField(
                "decimal",
                canonical_decimal_str(dec),
                mapping.unit_code,
                mapping.currency_code,
                mapping.scale_power10,
                "valid",
            ), None

        raise ValueError(f"unsupported semantic_type '{mapping.semantic_type}'")

    except (DecimalParseError, DateParseError, ValueError) as exc:
        code = (
            "DECIMAL_INVALID"
            if mapping.semantic_type in ("decimal", "currency_amount", "percentage", "quantity")
            else "DATE_INVALID"
            if mapping.semantic_type in ("date", "datetime")
            else "VALUE_INVALID"
        )
        issue = ValidationIssue(
            code=code,
            severity="error",
            message=str(exc),
            record_number=record_number,
            field_name=mapping.display_name,
            raw_value=raw_value,
        )
        return NormalizedField("null", None, None, None, 0, "invalid"), issue
