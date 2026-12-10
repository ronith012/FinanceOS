"""Chaos experiment (scenario #2 of the resilience test plan): controlled
load stress, observing thread-pool/connection-pool saturation and growing
latency.

FinanceOS has no separate app-server/worker tiers to stress independently --
it's one FastAPI process. The two real saturation points are: Starlette's
internal thread pool (sync route handlers run via anyio.to_thread, default
cap ~40 threads) and SQLAlchemy's connection pool for the SQLite engine
(default QueuePool: pool_size=5, max_overflow=10, so at most 15 connections
before a 16th caller queues for one). A burst bigger than that should queue
and slow down, not error out or deadlock -- that's the hypothesis.

Blast radius: one ephemeral tmp_path SQLite database via the `client`
fixture; the "stress" is a burst of real requests against it in-process, no
external load generator. Abort condition: the bounded as_completed(timeout=)
below -- a genuine deadlock fails the test instead of hanging the suite.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed

INSTRUMENT = {
    "display_name": "Acme Corp",
    "symbol": "ACME",
    "exchange": "NYSE",
    "asset_type": "equity",
    "quote_currency": "USD",
}


def _create_workspace_and_portfolio(client):
    wid = client.post("/api/v1/workspaces", json={"name": "Chaos Load", "synthetic": True}).json()["id"]
    pid = client.post(
        f"/api/v1/workspaces/{wid}/portfolios", json={"name": "Chaos Portfolio", "base_currency": "USD"}
    ).json()["id"]
    return wid, pid


def test_burst_of_concurrent_requests_degrades_gracefully_not_catastrophically(client):
    """Hypothesis: a burst well beyond the connection pool's steady-state
    size (30 concurrent requests vs. a 5+10 pool) queues and gets slower,
    but every request still completes successfully and the whole burst
    finishes in a bounded time -- no errors, no deadlock, no unbounded
    latency blowup."""
    wid, pid = _create_workspace_and_portfolio(client)
    client.post(
        f"/api/v1/portfolios/{pid}/transactions",
        json={
            "transaction_type": "buy",
            "occurred_at": "2024-01-01T00:00:00Z",
            "currency_code": "USD",
            "instrument": INSTRUMENT,
            "quantity": "100",
            "unit_price": "10",
        },
    )

    concurrency = 30

    def _timed_request(_i):
        start = time.monotonic()
        resp = client.get(f"/api/v1/portfolios/{pid}/positions")
        return resp.status_code, time.monotonic() - start

    overall_start = time.monotonic()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(_timed_request, i) for i in range(concurrency)]
        results = [f.result(timeout=30) for f in as_completed(futures, timeout=30)]
    overall_elapsed = time.monotonic() - overall_start

    statuses = [status for status, _ in results]
    durations = sorted(d for _, d in results)
    p50 = durations[len(durations) // 2]
    p95 = durations[int(len(durations) * 0.95) - 1]

    assert all(s == 200 for s in statuses), f"request errors under load burst: {statuses}"
    assert overall_elapsed < 30, (
        f"LATENCY BLOWUP: {concurrency} concurrent requests took {overall_elapsed:.2f}s total "
        f"(p50={p50:.3f}s, p95={p95:.3f}s) -- pool contention degraded far past queueing into a stall"
    )


def test_concurrent_writes_across_many_portfolios_do_not_serialize_unnecessarily(client):
    """Hypothesis: the per-portfolio lock added for the oversell race (see
    test_concurrent_writes.py) must not become a second bottleneck -- writes
    to *different* portfolios should proceed independently rather than all
    queuing behind one lock, which would turn a fix for one race into a new
    global serialization point under load."""
    wid = client.post("/api/v1/workspaces", json={"name": "Chaos Load Many", "synthetic": True}).json()["id"]
    portfolio_ids = [
        client.post(
            f"/api/v1/workspaces/{wid}/portfolios", json={"name": f"P{i}", "base_currency": "USD"}
        ).json()["id"]
        for i in range(10)
    ]

    def _buy(pid):
        return client.post(
            f"/api/v1/portfolios/{pid}/transactions",
            json={
                "transaction_type": "buy",
                "occurred_at": "2024-01-01T00:00:00Z",
                "currency_code": "USD",
                "instrument": INSTRUMENT,
                "quantity": "10",
                "unit_price": "10",
            },
        )

    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=len(portfolio_ids)) as pool:
        futures = [pool.submit(_buy, pid) for pid in portfolio_ids]
        responses = [f.result(timeout=15) for f in as_completed(futures, timeout=15)]
    elapsed = time.monotonic() - start

    assert all(r.status_code == 201 for r in responses), [r.status_code for r in responses]
    assert elapsed < 15, f"writes to {len(portfolio_ids)} different portfolios took {elapsed:.2f}s -- unexpected serialization"
