"""Canonical lowercase ID generation (05-data-rules.md / 03-data-model.md)."""
from __future__ import annotations

import uuid


def new_id() -> str:
    return str(uuid.uuid4()).lower()


def utc_now_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
