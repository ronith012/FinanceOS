"""Engine/connection factory. WAL mode, foreign keys enabled (03-data-model.md #1)."""
from __future__ import annotations

from sqlalchemy import Connection, create_engine, event
from sqlalchemy.engine import Engine


def create_db_engine(database_url: str) -> Engine:
    engine = create_engine(database_url, future=True)

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_connection, _connection_record):  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        if database_url.startswith("sqlite") and ":memory:" not in database_url:
            cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

    return engine


def init_schema(engine: Engine) -> None:
    from .schema import metadata

    metadata.create_all(engine)
