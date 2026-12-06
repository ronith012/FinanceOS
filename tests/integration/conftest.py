import os
import tempfile

import pytest
from fastapi.testclient import TestClient

from financeos.api.app import create_app
from financeos.config import load_settings


@pytest.fixture()
def client(tmp_path):
    db_path = tmp_path / "workspace.db"
    archive_path = tmp_path / "archive"
    settings = load_settings(database_url=f"sqlite:///{db_path}", session_token="test-token")
    app = create_app(settings, archive_dir=str(archive_path), allowed_origins=["*"])
    with TestClient(app) as c:
        c.headers.update({"Authorization": "Bearer test-token"})
        yield c
