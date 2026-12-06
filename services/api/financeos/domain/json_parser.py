"""JSON array/object-path and JSONL parsing (05-data-rules.md JSON/JSONL section).

Malformed JSONL lines become rejected records with a line locator rather
than aborting the whole parse; JSON record-path records that are not
objects are row-shape errors.
"""
from __future__ import annotations

import json

from ..errors import UnsupportedFormatError
from .csv_parser import ParsedRecord


def _flatten(obj, prefix: str = "") -> dict[str, str]:
    """Flattens nested keys to escaped JSON-Pointer-like paths; arrays/objects
    remain raw-only (serialized as JSON text) in MVP."""
    flat: dict[str, str] = {}
    if isinstance(obj, dict):
        for key, value in obj.items():
            escaped = key.replace("~", "~0").replace("/", "~1")
            path = f"{prefix}/{escaped}" if prefix else escaped
            if isinstance(value, (dict, list)):
                flat[path] = json.dumps(value, separators=(",", ":"))
            elif value is None:
                flat[path] = ""
            else:
                flat[path] = str(value) if not isinstance(value, bool) else ("true" if value else "false")
        return flat
    raise ValueError("record is not a JSON object")


def _resolve_record_path(document, record_path: str | None):
    if record_path is None:
        return document
    node = document
    for segment in record_path.strip("/").split("/"):
        key = segment.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and key in node:
            node = node[key]
        else:
            raise UnsupportedFormatError(f"json_record_path '{record_path}' not found in document")
    return node


def parse_json(
    raw_bytes: bytes,
    *,
    record_path: str | None = None,
    encoding: str = "utf-8",
) -> tuple[list[str], list[ParsedRecord], int]:
    try:
        text = raw_bytes.decode(encoding)
        document = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UnsupportedFormatError(f"invalid JSON document: {exc}") from exc

    array = _resolve_record_path(document, record_path)
    if not isinstance(array, list):
        raise UnsupportedFormatError("json_record_path must resolve to an array of objects")

    records: list[ParsedRecord] = []
    headers: list[str] = []
    for idx, item in enumerate(array):
        record_number = idx + 1
        try:
            flat = _flatten(item)
        except ValueError:
            flat = {"$error": "row-shape-invalid"}
        for key in flat:
            if key not in headers:
                headers.append(key)
        records.append(
            ParsedRecord(
                source_record_number=record_number,
                source_record_locator=f"json:record:{record_number}",
                raw_values=flat,
            )
        )
    return headers, records, len(records)


def parse_jsonl(raw_bytes: bytes, *, encoding: str = "utf-8") -> tuple[list[str], list[ParsedRecord], int]:
    try:
        text = raw_bytes.decode(encoding)
    except UnicodeDecodeError as exc:
        raise UnsupportedFormatError(f"cannot decode JSONL using encoding '{encoding}'") from exc

    lines = text.splitlines()
    records: list[ParsedRecord] = []
    headers: list[str] = []
    record_number = 0
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        record_number += 1
        try:
            item = json.loads(line)
            flat = _flatten(item)
        except (json.JSONDecodeError, ValueError):
            flat = {"$error": "malformed-jsonl-line", "$line": str(line_number)}
        for key in flat:
            if key not in headers:
                headers.append(key)
        records.append(
            ParsedRecord(
                source_record_number=record_number,
                source_record_locator=f"jsonl:line:{line_number}",
                raw_values=flat,
            )
        )
    return headers, records, len(records)
