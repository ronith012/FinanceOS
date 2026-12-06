"""Workspace lifecycle (01-prd.md journeys, 04-api-contracts.md)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.engine import Engine

from ..errors import NotFoundError, ValidationErrorApp
from ..ids import new_id, utc_now_iso
from ..persistence.schema import workspace

SCHEMA_VERSION = 1


class WorkspaceService:
    def __init__(self, engine: Engine):
        self.engine = engine

    def create(self, name: str, synthetic: bool = False) -> dict:
        if not (1 <= len(name) <= 120):
            raise ValidationErrorApp("workspace name must be 1-120 characters")
        now = utc_now_iso()
        row = {
            "id": new_id(),
            "name": name,
            "created_at": now,
            "updated_at": now,
            "schema_version": SCHEMA_VERSION,
            "synthetic": 1 if synthetic else 0,
        }
        with self.engine.begin() as conn:
            conn.execute(workspace.insert().values(**row))
        return row

    def list(self) -> list[dict]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(workspace)).mappings().all()
        return [dict(r) for r in rows]

    def get(self, workspace_id: str) -> dict:
        with self.engine.connect() as conn:
            row = conn.execute(select(workspace).where(workspace.c.id == workspace_id)).mappings().first()
        if row is None:
            raise NotFoundError(f"workspace '{workspace_id}' not found")
        return dict(row)
