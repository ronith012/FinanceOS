"""initial schema (03-data-model.md)

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-06
"""
from __future__ import annotations

from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    from financeos.persistence.schema import metadata

    bind = op.get_bind()
    metadata.create_all(bind)


def downgrade() -> None:
    from financeos.persistence.schema import metadata

    bind = op.get_bind()
    metadata.drop_all(bind)
