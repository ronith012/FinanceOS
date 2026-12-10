"""Concurrency chaos experiments (scenario #5 of the resilience test plan):
send concurrent requests for the same portfolio position / import and check
for duplicate transactions or negative inventory.

FinanceOS is a single-process FastAPI + SQLite app with no network boundary
between "services" (no order/payment microservices, no message broker), so
there is nothing for Toxiproxy/Chaos Mesh/Pumba to sit between. The one real
concurrency surface is multiple HTTP requests racing against the same
in-process service objects and SQLite file. These tests exercise that
surface directly with real OS threads hitting a live TestClient (FastAPI
dispatches sync route handlers to a thread pool, so this is genuine
concurrent execution, not simulated).

Blast radius: each test gets its own ephemeral tmp_path SQLite database via
the existing `client` fixture (tests/integration/conftest.py) — nothing
shared with any other test, session, or real data. Abort condition: none
needed; a stuck request would simply fail the test's own bounded thread-pool
`as_completed()` wait, it cannot hang the suite.
"""
from __future__ import annotations

import io
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path


def _create_workspace(client):
    resp = client.post("/api/v1/workspaces", json={"name": "Chaos Sample", "synthetic": True})
    assert resp.status_code == 201
    return resp.json()["id"]


def test_concurrent_full_position_sells_do_not_oversell(client):
    """Hypothesis: firing N concurrent requests to sell an entire position
    must not let more than one of them succeed — the ledger's oversell
    invariant (services/api/financeos/domain/ledger.py) must hold under
    concurrent writers, not just sequential ones.

    PortfolioService.add_transaction reads the existing ledger, validates
    the candidate transaction against it in Python, and only then opens a
    *separate* `engine.begin()` write -- three unsynchronized steps with no
    lock spanning them. Concurrent requests can each read the same
    pre-sell state, each validate successfully against it, and each insert,
    oversold ledger.
    """
    wid = _create_workspace(client)
    pid = client.post(
        f"/api/v1/workspaces/{wid}/portfolios", json={"name": "Chaos Portfolio", "base_currency": "USD"}
    ).json()["id"]

    instrument = {
        "display_name": "Acme Corp",
        "symbol": "ACME",
        "exchange": "NYSE",
        "asset_type": "equity",
        "quote_currency": "USD",
    }
    buy = client.post(
        f"/api/v1/portfolios/{pid}/transactions",
        json={
            "transaction_type": "buy",
            "occurred_at": "2024-01-01T00:00:00Z",
            "currency_code": "USD",
            "instrument": instrument,
            "quantity": "10",
            "unit_price": "100",
        },
    )
    assert buy.status_code == 201, buy.text

    sell_payload = {
        "transaction_type": "sell",
        "occurred_at": "2024-01-02T00:00:00Z",
        "currency_code": "USD",
        "instrument": instrument,
        "quantity": "10",
        "unit_price": "110",
    }

    concurrency = 8

    def _sell(_i):
        return client.post(f"/api/v1/portfolios/{pid}/transactions", json=sell_payload)

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(_sell, i) for i in range(concurrency)]
        responses = [f.result(timeout=30) for f in as_completed(futures, timeout=30)]

    succeeded = [r for r in responses if r.status_code == 201]
    rejected = [r for r in responses if r.status_code == 409]
    other = [r for r in responses if r.status_code not in (201, 409)]

    positions = client.get(f"/api/v1/portfolios/{pid}/positions").json()
    remaining_qty = next((p["quantity"] for p in positions["positions"] if p["instrument_id"]), "0")

    assert not other, f"unexpected status codes: {[r.status_code for r in other]}"
    # The invariant that matters: however many of the N racing sells were
    # accepted, the ledger must never go net-negative on the position.
    assert float(remaining_qty) >= 0, (
        f"NEGATIVE INVENTORY: {len(succeeded)}/{concurrency} concurrent full-position "
        f"sells were accepted (expected at most 1); remaining quantity={remaining_qty}"
    )
    assert len(succeeded) <= 1, (
        f"DUPLICATE SELL: {len(succeeded)} of {concurrency} concurrent requests to sell "
        f"the same 10-share position were both accepted (only one should have won the race); "
        f"{len(rejected)} correctly rejected as oversell"
    )


def test_concurrent_commit_of_same_import_does_not_duplicate_dataset(client):
    """Hypothesis: calling commit twice (here, concurrently) on the same
    already-validated import_id must not create two datasets from the same
    staged bytes.

    ImportService._staged entries are never cleared or marked committed
    inside commit() (services/api/financeos/services/import_service.py),
    so nothing stops the same import_id from being committed more than
    once, racy or not.
    """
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
        json={"dataset_name": "chaos-concurrent-commit", "fields": fields},
    )

    concurrency = 5

    def _commit(_i):
        return client.post(
            f"/api/v1/workspaces/{wid}/imports/{import_id}/commit", json={"accept_mode": "all_valid"}
        )

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(_commit, i) for i in range(concurrency)]
        responses = [f.result(timeout=30) for f in as_completed(futures, timeout=30)]

    succeeded = [r for r in responses if r.status_code == 201]

    datasets = client.get(f"/api/v1/workspaces/{wid}/datasets").json()["items"]
    matching = [d for d in datasets if d["name"] == "chaos-concurrent-commit"]

    assert len(succeeded) <= 1, (
        f"DUPLICATE COMMIT: {len(succeeded)} of {concurrency} concurrent commit calls on the "
        f"same import_id were accepted (only the first should have succeeded)"
    )
    assert len(matching) <= 1, (
        f"DUPLICATE DATASET: found {len(matching)} datasets named 'chaos-concurrent-commit' "
        f"from a single staged import committed {concurrency} times concurrently"
    )
