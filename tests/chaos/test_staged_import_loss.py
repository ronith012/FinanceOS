"""Chaos experiment (scenario #4 of the resilience test plan): stop
consumers while producers keep publishing, and check for lost messages /
dead-letter behavior.

FinanceOS has no message broker. The one piece of state that plays the same
role as an in-flight Kafka message is a *staged* (previewed + validated but
not yet committed) import: it lives only in ImportService._staged, an
in-process dict, never the database. If the backend process restarts while
an import is staged -- the FinanceOS equivalent of "the consumer stops" --
that staged import is gone, exactly like an unacked message with no durable
log behind it.

The resilience question isn't "can we prevent the loss" (there's no
durability layer to add short of persisting every preview, which the data
model deliberately avoids -- previews are cheap to redo) -- it's: does
losing it fail *cleanly*? A dangling reference should produce a clear 404,
never a crash, data corruption, or a permanently wedged workspace.

Blast radius: one ephemeral tmp_path SQLite database via the `client`
fixture. "Restart" is simulated by discarding the ImportService's in-memory
staging dict and replacing it with a fresh one -- exactly what a real process
restart does, while leaving the (real, persisted) database untouched.
"""
from __future__ import annotations

import io
from pathlib import Path


def _create_workspace(client):
    resp = client.post("/api/v1/workspaces", json={"name": "Chaos Restart", "synthetic": True})
    assert resp.status_code == 201
    return resp.json()["id"]


def test_committing_an_import_staged_before_a_restart_fails_cleanly_not_catastrophically(client):
    """Hypothesis: calling validate/commit on an import_id that existed
    before a simulated restart returns a clean 404 (NotFoundError), not a
    crash or a silent no-op, and the rest of the app keeps working
    normally afterward."""
    wid = _create_workspace(client)
    fixtures_dir = Path(__file__).resolve().parents[2] / "fixtures" / "synthetic"
    csv_bytes = (fixtures_dir / "company_revenue.csv").read_bytes()

    preview = client.post(
        f"/api/v1/workspaces/{wid}/imports/preview",
        files={"file": ("company_revenue.csv", io.BytesIO(csv_bytes), "text/csv")},
        data={"file_format": "csv"},
    )
    import_id = preview.json()["import_id"]
    assert import_id in client.app.state.import_service._staged

    # Simulate a process restart: the in-memory staging dict is wiped, but
    # the (already-empty, since nothing was committed yet) database persists.
    client.app.state.import_service._staged.clear()

    fields = [
        {"source_name": "company", "semantic_type": "text"},
        {"source_name": "period", "semantic_type": "text"},
        {"source_name": "revenue", "semantic_type": "currency_amount", "currency_code": "USD"},
        {"source_name": "currency", "semantic_type": "text"},
    ]
    validate_resp = client.post(
        f"/api/v1/workspaces/{wid}/imports/{import_id}/validate",
        json={"dataset_name": "lost-after-restart", "fields": fields},
    )
    assert validate_resp.status_code == 404, (
        f"UNCLEAN FAILURE: validating a staged import lost to a simulated restart returned "
        f"{validate_resp.status_code} instead of a clean 404: {validate_resp.text}"
    )

    commit_resp = client.post(
        f"/api/v1/workspaces/{wid}/imports/{import_id}/commit", json={"accept_mode": "all_valid"}
    )
    assert commit_resp.status_code == 404, (
        f"UNCLEAN FAILURE: committing a staged import lost to a simulated restart returned "
        f"{commit_resp.status_code} instead of a clean 404: {commit_resp.text}"
    )

    # Recovery: the workspace itself, and the ability to start a brand-new
    # import, must be completely unaffected by the lost staged import.
    retry_preview = client.post(
        f"/api/v1/workspaces/{wid}/imports/preview",
        files={"file": ("company_revenue.csv", io.BytesIO(csv_bytes), "text/csv")},
        data={"file_format": "csv"},
    )
    new_import_id = retry_preview.json()["import_id"]
    client.post(
        f"/api/v1/workspaces/{wid}/imports/{new_import_id}/validate",
        json={"dataset_name": "redone-after-restart", "fields": fields},
    )
    recommit = client.post(
        f"/api/v1/workspaces/{wid}/imports/{new_import_id}/commit", json={"accept_mode": "all_valid"}
    )
    assert recommit.status_code == 201, (
        f"the workspace could not accept a fresh import after a simulated restart: {recommit.text}"
    )
