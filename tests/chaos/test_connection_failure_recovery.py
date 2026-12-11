"""Chaos experiment (scenario #3 of the resilience test plan): terminate the
database connection mid-transaction and check rollback, recovery, and data
consistency.

FinanceOS has no separate DB server to sever a network connection to --
SQLite is an in-process file, and the only "connection" is a Python-level
SQLAlchemy Connection. The real equivalent here is a write failing partway
through a multi-statement transaction (a disk I/O error, an OS-level kill of
the process mid-write, a dropped file handle): does the already-open
`engine.begin()` block roll back *everything* it had written so far, and can
the app make a brand-new connection afterward and keep working, rather than
being left in some half-committed or permanently-locked state?

Blast radius: an ephemeral tmp_path SQLite database via the `client` fixture,
and the only "failure" injected is a monkeypatched Connection.execute that
raises on a specific statement -- nothing touches a real connection pool or
persists past the test.
"""
from __future__ import annotations

import io
from pathlib import Path

from sqlalchemy.engine import Connection

from financeos.persistence.schema import dataset_record


def _create_workspace(client):
    resp = client.post("/api/v1/workspaces", json={"name": "Chaos Sample", "synthetic": True})
    assert resp.status_code == 201
    return resp.json()["id"]


def test_commit_failure_midway_through_transaction_rolls_back_fully(client, monkeypatch):
    """Hypothesis: if the DB write inside ImportService.commit() fails after
    some statements have already executed (source_file + dataset +
    dataset_field rows, say), the whole transaction must roll back -- no
    dataset row should be left behind -- and a later commit of a *different*
    import on the same service must still succeed (the failure must not
    wedge the connection/engine)."""
    wid = _create_workspace(client)
    fixtures_dir = Path(__file__).resolve().parents[2] / "fixtures" / "synthetic"
    csv_bytes = (fixtures_dir / "company_revenue.csv").read_bytes()

    preview = client.post(
        f"/api/v1/workspaces/{wid}/imports/preview",
        files={"file": ("company_revenue.csv", io.BytesIO(csv_bytes), "text/csv")},
        data={"file_format": "csv"},
    )
    import_id = preview.json()["import_id"]
    fields = [
        {"source_name": "company", "semantic_type": "text"},
        {"source_name": "period", "semantic_type": "text"},
        {"source_name": "revenue", "semantic_type": "currency_amount", "currency_code": "USD"},
        {"source_name": "currency", "semantic_type": "text"},
    ]
    client.post(
        f"/api/v1/workspaces/{wid}/imports/{import_id}/validate",
        json={"dataset_name": "chaos-connection-drop", "fields": fields},
    )

    # Let the first dataset_record insert through (so source_file, dataset,
    # and dataset_field rows are already written in this transaction), then
    # simulate a dropped connection on the second one.
    real_execute = Connection.execute
    call_count = {"dataset_record": 0}

    def flaky_execute(self, statement, *args, **kwargs):
        if getattr(statement, "table", None) is dataset_record:
            call_count["dataset_record"] += 1
            if call_count["dataset_record"] == 2:
                raise RuntimeError("simulated connection drop mid-transaction")
        return real_execute(self, statement, *args, **kwargs)

    monkeypatch.setattr(Connection, "execute", flaky_execute)

    try:
        client.post(f"/api/v1/workspaces/{wid}/imports/{import_id}/commit", json={"accept_mode": "all_valid"})
        raised = False
    except RuntimeError:
        raised = True
    assert raised, "expected the simulated connection drop to propagate out of commit()"

    monkeypatch.undo()

    # Full rollback: nothing from the failed transaction should be visible,
    # not even the rows written before the injected failure.
    datasets = client.get(f"/api/v1/workspaces/{wid}/datasets").json()["items"]
    assert not any(d["name"] == "chaos-connection-drop" for d in datasets), (
        "PARTIAL COMMIT: a dataset row survived a transaction that crashed "
        "partway through -- engine.begin() did not roll back fully"
    )

    # Connection/engine recovery: a fresh commit attempt (new import_id,
    # same service/engine) must still work after the failure.
    preview2 = client.post(
        f"/api/v1/workspaces/{wid}/imports/preview",
        files={"file": ("company_revenue.csv", io.BytesIO(csv_bytes), "text/csv")},
        data={"file_format": "csv"},
    )
    import_id2 = preview2.json()["import_id"]
    client.post(
        f"/api/v1/workspaces/{wid}/imports/{import_id2}/validate",
        json={"dataset_name": "chaos-connection-drop-retry", "fields": fields},
    )
    commit2 = client.post(
        f"/api/v1/workspaces/{wid}/imports/{import_id2}/commit", json={"accept_mode": "all_valid"}
    )
    assert commit2.status_code == 201, (
        f"CONNECTION NOT RECOVERED: a later, unrelated commit failed after the simulated drop: {commit2.text}"
    )


def test_commit_failure_allows_retry_of_the_same_import(client, monkeypatch):
    """Hypothesis: retrying the *same* import_id after its commit crashed
    mid-transaction should succeed -- the import must not be left
    permanently marked "committed" when nothing was actually persisted."""
    wid = _create_workspace(client)
    fixtures_dir = Path(__file__).resolve().parents[2] / "fixtures" / "synthetic"
    csv_bytes = (fixtures_dir / "company_revenue.csv").read_bytes()

    preview = client.post(
        f"/api/v1/workspaces/{wid}/imports/preview",
        files={"file": ("company_revenue.csv", io.BytesIO(csv_bytes), "text/csv")},
        data={"file_format": "csv"},
    )
    import_id = preview.json()["import_id"]
    fields = [
        {"source_name": "company", "semantic_type": "text"},
        {"source_name": "period", "semantic_type": "text"},
        {"source_name": "revenue", "semantic_type": "currency_amount", "currency_code": "USD"},
        {"source_name": "currency", "semantic_type": "text"},
    ]
    client.post(
        f"/api/v1/workspaces/{wid}/imports/{import_id}/validate",
        json={"dataset_name": "chaos-retry-same-import", "fields": fields},
    )

    real_execute = Connection.execute

    def always_fail_on_dataset(self, statement, *args, **kwargs):
        if getattr(statement, "table", None) is dataset_record:
            raise RuntimeError("simulated connection drop mid-transaction")
        return real_execute(self, statement, *args, **kwargs)

    monkeypatch.setattr(Connection, "execute", always_fail_on_dataset)
    try:
        client.post(f"/api/v1/workspaces/{wid}/imports/{import_id}/commit", json={"accept_mode": "all_valid"})
        raised = False
    except RuntimeError:
        raised = True
    assert raised
    monkeypatch.undo()

    retry = client.post(f"/api/v1/workspaces/{wid}/imports/{import_id}/commit", json={"accept_mode": "all_valid"})
    assert retry.status_code == 201, (
        "STUCK IMPORT: retrying the same import_id after its commit crashed mid-transaction was rejected "
        f"instead of succeeding (import left permanently marked committed with nothing persisted): {retry.text}"
    )
