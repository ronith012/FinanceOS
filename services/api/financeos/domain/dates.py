"""Explicit date/period parsing (05-data-rules.md #2, #4).

Ambiguous forms are rejected rather than guessed; timezone-less instants
require an explicit timezone policy or are rejected as ambiguous.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

_ISO_DATE_RE = __import__("re").compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_DATETIME_RE = __import__("re").compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:?\d{2})?$"
)


class DateParseError(ValueError):
    def __init__(self, raw_text: str, reason: str):
        super().__init__(f"cannot parse date '{raw_text}': {reason}")
        self.raw_text = raw_text
        self.reason = reason


def parse_iso_date(raw_text: str, explicit_format: str | None = None) -> date:
    text = raw_text.strip()
    if explicit_format:
        try:
            return datetime.strptime(text, explicit_format).date()
        except ValueError as exc:
            raise DateParseError(raw_text, f"does not match format {explicit_format}") from exc
    if not _ISO_DATE_RE.match(text):
        raise DateParseError(raw_text, "ambiguous date; requires ISO 8601 or an explicit format")
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise DateParseError(raw_text, "invalid ISO date") from exc


def parse_utc_datetime(raw_text: str, *, assume_timezone: str | None = None) -> datetime:
    text = raw_text.strip()
    if not _ISO_DATETIME_RE.match(text):
        raise DateParseError(raw_text, "ambiguous datetime; requires ISO 8601 with explicit timezone")
    normalized = text.replace(" ", "T")
    has_tz = normalized.endswith("Z") or _has_explicit_offset(normalized)
    if not has_tz:
        if assume_timezone != "UTC":
            raise DateParseError(
                raw_text, "timezone-less instant requires an explicit timezone policy (UTC)"
            )
        normalized += "Z"
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise DateParseError(raw_text, "invalid ISO datetime") from exc
    return dt.astimezone(timezone.utc)


def _has_explicit_offset(text: str) -> bool:
    tail = text[10:]
    return "+" in tail or (tail.count("-") > 0)
