"""Bounded CSV parser preserving raw values (05-data-rules.md CSV section).

No DB mutations here: ImportParser.parse(file, options) -> Preview.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

from ..errors import RowLimitExceededError, UnsupportedFormatError

DEFAULT_MAX_ROWS = 1_000_000
DEFAULT_MAX_COLUMNS = 500
DEFAULT_PREVIEW_ROWS = 100


@dataclass
class ParsedRecord:
    source_record_number: int  # one-based data-record ordinal
    source_record_locator: str  # e.g. "csv:row:12"
    raw_values: dict[str, str]  # display/source header -> raw text (never coerced)


@dataclass
class CsvParseResult:
    headers: list[str]
    display_headers: list[str]
    records: list[ParsedRecord]
    total_record_count: int
    truncated: bool = False
    duplicate_headers: list[str] = field(default_factory=list)


def _decode(raw_bytes: bytes, encoding: str) -> str:
    try:
        text = raw_bytes.decode(encoding)
    except (LookupError, UnicodeDecodeError) as exc:
        raise UnsupportedFormatError(
            f"cannot decode file using encoding '{encoding}'", {"encoding": encoding}
        ) from exc
    if encoding.lower() in ("utf-8-sig", "utf-8") and text.startswith("﻿"):
        text = text.lstrip("﻿")
    return text


def _stable_display_headers(source_headers: list[str]) -> tuple[list[str], list[str]]:
    seen: dict[str, int] = {}
    display: list[str] = []
    duplicates: list[str] = []
    for idx, name in enumerate(source_headers):
        key = name if name != "" else f"column_{idx + 1}"
        if key in seen:
            seen[key] += 1
            duplicates.append(key)
            display.append(f"{key} ({seen[key]})")
        else:
            seen[key] = 0
            display.append(key)
    return display, duplicates


def parse_csv(
    raw_bytes: bytes,
    *,
    delimiter: str = ",",
    encoding: str = "utf-8-sig",
    header_row: int = 1,
    max_rows: int = DEFAULT_MAX_ROWS,
    max_columns: int = DEFAULT_MAX_COLUMNS,
    limit_records: int | None = None,
    enforce_row_limit: bool = True,
) -> CsvParseResult:
    text = _decode(raw_bytes, encoding)
    buf = io.StringIO(text)
    reader = csv.reader(buf, delimiter=delimiter)

    rows = list(reader)
    if header_row < 1 or header_row > len(rows):
        raise UnsupportedFormatError("header_row out of range for file")

    source_headers = rows[header_row - 1]
    if len(source_headers) > max_columns:
        raise UnsupportedFormatError(
            "column count exceeds limit", {"columns": len(source_headers), "limit": max_columns}
        )
    display_headers, duplicates = _stable_display_headers(source_headers)

    data_rows = rows[header_row:]
    total_record_count = len(data_rows)
    if enforce_row_limit and total_record_count > max_rows:
        raise RowLimitExceededError(
            "row count exceeds limit", {"rows": total_record_count, "limit": max_rows}
        )

    truncated = False
    rows_to_parse = data_rows
    if limit_records is not None and total_record_count > limit_records:
        rows_to_parse = data_rows[:limit_records]
        truncated = True

    records: list[ParsedRecord] = []
    for offset, row in enumerate(rows_to_parse):
        record_number = offset + 1
        raw_values: dict[str, str] = {}
        for col_idx, header in enumerate(display_headers):
            raw_values[header] = row[col_idx] if col_idx < len(row) else ""
        records.append(
            ParsedRecord(
                source_record_number=record_number,
                source_record_locator=f"csv:row:{record_number}",
                raw_values=raw_values,
            )
        )

    return CsvParseResult(
        headers=source_headers,
        display_headers=display_headers,
        records=records,
        total_record_count=total_record_count,
        truncated=truncated,
        duplicate_headers=duplicates,
    )
