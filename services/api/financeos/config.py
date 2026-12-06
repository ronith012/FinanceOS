"""Runtime configuration and operational defaults (02-architecture.md #6,
04-api-contracts.md #7)."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    session_token: str
    max_file_bytes: int = 250 * 1024 * 1024
    max_import_rows: int = 1_000_000
    max_import_columns: int = 500
    preview_sample_rows: int = 100
    record_page_max: int = 500
    record_page_default: int = 100


def load_settings(database_url: str | None = None, session_token: str | None = None) -> Settings:
    import secrets

    return Settings(
        database_url=database_url or os.environ.get("FINANCEOS_DB_URL", "sqlite:///financeos_workspace.db"),
        session_token=session_token or os.environ.get("FINANCEOS_SESSION_TOKEN") or secrets.token_urlsafe(32),
    )
