"""Validator.validate(preview, mapping) -> ValidationReport (02-architecture.md #5).

Stable issue codes and severities; never silently coerces missing/ambiguous
values (05-data-rules.md #2).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .csv_parser import ParsedRecord
from .normalizer import normalize_field
from .schema import FieldMapping, NormalizedField, ValidationIssue


@dataclass
class ValidationReport:
    total: int
    valid_count: int
    invalid_count: int
    warning_count: int
    issues: list[ValidationIssue]
    normalized_by_record: dict[int, dict[str, NormalizedField]]
    record_valid: dict[int, bool] = field(default_factory=dict)


def validate_records(
    records: list[ParsedRecord], mappings: list[FieldMapping]
) -> ValidationReport:
    seen_source_names: dict[str, int] = {}
    issues: list[ValidationIssue] = []
    for m in mappings:
        seen_source_names[m.source_name] = seen_source_names.get(m.source_name, 0) + 1
    for name, count in seen_source_names.items():
        if count > 1:
            issues.append(
                ValidationIssue(
                    code="DUPLICATE_FIELD",
                    severity="error",
                    message=f"source field '{name}' is mapped more than once",
                    field_name=name,
                )
            )

    normalized_by_record: dict[int, dict[str, NormalizedField]] = {}
    record_valid: dict[int, bool] = {}
    invalid_count = 0
    warning_count = 0

    for record in records:
        row_fields: dict[str, NormalizedField] = {}
        row_has_error = False
        for mapping in mappings:
            if mapping.source_name not in record.raw_values:
                issues.append(
                    ValidationIssue(
                        code="ROW_SHAPE_INVALID",
                        severity="error",
                        message=f"record is missing field '{mapping.source_name}'",
                        record_number=record.source_record_number,
                        field_name=mapping.source_name,
                    )
                )
                row_has_error = True
                continue
            raw_value = record.raw_values[mapping.source_name]
            normalized, issue = normalize_field(raw_value, mapping, record_number=record.source_record_number)
            row_fields[mapping.display_name] = normalized
            if issue is not None:
                issues.append(issue)
                if issue.severity == "error":
                    row_has_error = True
                elif issue.severity == "warning":
                    warning_count += 1

        normalized_by_record[record.source_record_number] = row_fields
        record_valid[record.source_record_number] = not row_has_error
        if row_has_error:
            invalid_count += 1

    total = len(records)
    valid_count = total - invalid_count
    return ValidationReport(
        total=total,
        valid_count=valid_count,
        invalid_count=invalid_count,
        warning_count=warning_count,
        issues=issues,
        normalized_by_record=normalized_by_record,
        record_valid=record_valid,
    )
