"""Golden journey for the AI adapter/consent flow (FOS-030..034):
context preview -> explicit consent bound to an exact hash -> grounded
answer with citations -> consent invalidated by a question change ->
clear history, all against the real FastAPI app with the deterministic
FakeProvider (no network, no real credentials; 06-security-testing.md)."""
import io
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "synthetic"


def _create_workspace_with_dataset(client):
    resp = client.post("/api/v1/workspaces", json={"name": "AI Journey", "synthetic": True})
    wid = resp.json()["id"]
    csv_bytes = (FIXTURES / "company_revenue.csv").read_bytes()
    preview = client.post(
        f"/api/v1/workspaces/{wid}/imports/preview",
        files={"file": ("company_revenue.csv", io.BytesIO(csv_bytes), "text/csv")},
        data={"file_format": "csv"},
    )
    import_id = preview.json()["import_id"]
    client.post(
        f"/api/v1/workspaces/{wid}/imports/{import_id}/validate",
        json={
            "dataset_name": "Synthetic revenue",
            "fields": [
                {"source_name": "company", "semantic_type": "text"},
                {"source_name": "revenue", "semantic_type": "decimal"},
                {"source_name": "period", "semantic_type": "text"},
                {"source_name": "currency", "semantic_type": "text"},
            ],
        },
    )
    commit = client.post(
        f"/api/v1/workspaces/{wid}/imports/{import_id}/commit", json={"accept_mode": "all_or_nothing"}
    )
    return wid, commit.json()["dataset_id"]


def test_providers_endpoint_exposes_no_secrets(client):
    resp = client.get("/api/v1/ai/providers")
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert any(p["provider_id"] == "fake-deterministic" for p in items)
    assert all("secret" not in str(p).lower() and "key" not in str(p).lower() for p in items)


def test_answer_requires_consent_first(client):
    wid, dataset_id = _create_workspace_with_dataset(client)
    resp = client.post(
        f"/api/v1/workspaces/{wid}/ai/answers",
        json={
            "consent_id": "nonexistent",
            "question": "What is the revenue?",
            "dataset_ids": [dataset_id],
            "provider_id": "fake-deterministic",
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "CONSENT_REQUIRED"


def test_full_consent_ask_citation_and_clear_history_journey(client):
    wid, dataset_id = _create_workspace_with_dataset(client)
    question = "What is the revenue?"

    preview = client.post(
        "/api/v1/ai/context-preview",
        json={
            "workspace_id": wid,
            "question": question,
            "dataset_ids": [dataset_id],
            "provider_id": "fake-deterministic",
        },
    )
    assert preview.status_code == 200
    preview_body = preview.json()
    assert preview_body["requires_consent"] is True
    assert preview_body["context_hash"]
    assert preview_body["estimated_tokens"] > 0

    consent = client.post(
        "/api/v1/ai/consents",
        json={
            "workspace_id": wid,
            "provider_id": preview_body["provider_id"],
            "context_hash": preview_body["context_hash"],
            "data_scope": preview_body["data_scope"],
        },
    )
    assert consent.status_code == 201
    consent_id = consent.json()["consent_id"]

    answer = client.post(
        f"/api/v1/workspaces/{wid}/ai/answers",
        json={
            "consent_id": consent_id,
            "question": question,
            "dataset_ids": [dataset_id],
            "provider_id": "fake-deterministic",
            "save_enabled": True,
        },
    )
    assert answer.status_code == 200
    body = answer.json()
    assert body["status"] == "answered"
    assert body["citations"], "answer should cite at least one real record"
    for claim in body["claims"]:
        assert claim["citation_ids"], "every surfaced claim must carry a real citation"
    for citation in body["citations"]:
        assert citation["record_id"]
        assert citation["source_record_locator"]
    conversation_id = body["conversation_id"]
    assert conversation_id

    convo = client.get(f"/api/v1/ai/conversations/{conversation_id}")
    assert convo.status_code == 200
    assert len(convo.json()["messages"]) == 2

    # Changing the question invalidates the previously granted consent -
    # the server recomputes the hash itself rather than trusting the client.
    stale = client.post(
        f"/api/v1/workspaces/{wid}/ai/answers",
        json={
            "consent_id": consent_id,
            "question": "What is the margin?",
            "dataset_ids": [dataset_id],
            "provider_id": "fake-deterministic",
        },
    )
    assert stale.status_code == 403
    assert stale.json()["error"]["code"] == "CONSENT_REQUIRED"

    clear = client.delete(f"/api/v1/ai/conversations/{conversation_id}")
    assert clear.status_code == 204
    assert client.get(f"/api/v1/ai/conversations/{conversation_id}").status_code == 404


def test_provider_error_trigger_surfaces_as_provider_error_status(client):
    wid, dataset_id = _create_workspace_with_dataset(client)
    question = "__ERROR__ what is the revenue?"
    preview = client.post(
        "/api/v1/ai/context-preview",
        json={"workspace_id": wid, "question": question, "dataset_ids": [dataset_id], "provider_id": "fake-deterministic"},
    ).json()
    consent_id = client.post(
        "/api/v1/ai/consents",
        json={
            "workspace_id": wid,
            "provider_id": preview["provider_id"],
            "context_hash": preview["context_hash"],
            "data_scope": preview["data_scope"],
        },
    ).json()["consent_id"]

    answer = client.post(
        f"/api/v1/workspaces/{wid}/ai/answers",
        json={
            "consent_id": consent_id,
            "question": question,
            "dataset_ids": [dataset_id],
            "provider_id": "fake-deterministic",
        },
    )
    assert answer.status_code == 200
    assert answer.json()["status"] == "provider_error"
    assert answer.json()["answer"] == ""
