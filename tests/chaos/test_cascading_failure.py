"""Chaos experiment (scenario #6 of the resilience test plan): combine a
dependency failure with concurrent load during active requests, to look for
cascading failures.

FinanceOS has no network latency or separate dependency process to restart,
but it does now have two independent defenses from earlier experiments: a
per-portfolio lock (scenario #5) and a lock-guarded commit (scenario #3).
The cascading-failure risk with any lock-based fix is that an exception
inside the locked section leaves the lock held forever (Python's `with`
statement should prevent this, but "should" is exactly what chaos testing
is for) -- one failed request would then silently freeze every future
request to that portfolio, which is a far worse outcome than the original
bug.

Blast radius: one ephemeral tmp_path SQLite database via the `client`
fixture. The only "failure" injected is a monkeypatched Connection.execute
raising on one specific call.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed

from sqlalchemy.engine import Connection

from financeos.persistence.schema import portfolio_transaction

INSTRUMENT = {
    "display_name": "Acme Corp",
    "symbol": "ACME",
    "exchange": "NYSE",
    "asset_type": "equity",
    "quote_currency": "USD",
}


def test_a_failed_write_releases_its_portfolio_lock_for_later_requests(client, monkeypatch):
    """Hypothesis: if one request's write inside the per-portfolio lock
    raises (simulating a dropped connection mid-write), the lock must still
    be released -- later requests to the *same* portfolio must not hang or
    be rejected forever. A lock-based fix that leaks on the exception path
    would turn one failed request into a permanently frozen portfolio."""
    wid = client.post("/api/v1/workspaces", json={"name": "Chaos Cascade", "synthetic": True}).json()["id"]
    pid = client.post(
        f"/api/v1/workspaces/{wid}/portfolios", json={"name": "Chaos Portfolio", "base_currency": "USD"}
    ).json()["id"]

    real_execute = Connection.execute

    def fail_once_on_transaction_insert(self, statement, *args, **kwargs):
        if getattr(statement, "table", None) is portfolio_transaction:
            raise RuntimeError("simulated connection drop mid-write")
        return real_execute(self, statement, *args, **kwargs)

    monkeypatch.setattr(Connection, "execute", fail_once_on_transaction_insert)
    try:
        client.post(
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
        raised = False
    except RuntimeError:
        raised = True
    assert raised
    monkeypatch.undo()

    # The lock must be free now. Use a bounded-timeout thread so a leaked
    # lock fails this test instead of hanging the whole suite.
    def _retry_buy():
        return client.post(
            f"/api/v1/portfolios/{pid}/transactions",
            json={
                "transaction_type": "buy",
                "occurred_at": "2024-01-02T00:00:00Z",
                "currency_code": "USD",
                "instrument": INSTRUMENT,
                "quantity": "10",
                "unit_price": "10",
            },
        )

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(_retry_buy)
        resp = future.result(timeout=5)

    assert resp.status_code == 201, (
        f"CASCADING FAILURE: a later request to the same portfolio failed or hung after an earlier "
        f"write crashed mid-transaction -- the per-portfolio lock was not released: {resp.status_code}"
    )


def test_one_failing_request_does_not_block_concurrent_requests_to_other_portfolios(client, monkeypatch):
    """Hypothesis: a crash while holding portfolio A's lock must not affect
    portfolio B at all -- the per-portfolio design should mean failures
    don't cascade across unrelated portfolios."""
    wid = client.post("/api/v1/workspaces", json={"name": "Chaos Cascade Multi", "synthetic": True}).json()["id"]
    pid_a = client.post(
        f"/api/v1/workspaces/{wid}/portfolios", json={"name": "A", "base_currency": "USD"}
    ).json()["id"]
    pid_b = client.post(
        f"/api/v1/workspaces/{wid}/portfolios", json={"name": "B", "base_currency": "USD"}
    ).json()["id"]

    real_execute = Connection.execute

    def fail_on_transaction_insert(self, statement, *args, **kwargs):
        if getattr(statement, "table", None) is portfolio_transaction:
            raise RuntimeError("simulated connection drop mid-write")
        return real_execute(self, statement, *args, **kwargs)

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

    monkeypatch.setattr(Connection, "execute", fail_on_transaction_insert)
    with ThreadPoolExecutor(max_workers=2) as pool:
        future_a = pool.submit(_buy, pid_a)
        future_b = pool.submit(_buy, pid_b)
        try:
            future_a.result(timeout=5)
            a_raised = False
        except RuntimeError:
            a_raised = True
        try:
            future_b.result(timeout=5)
            b_raised = False
        except RuntimeError:
            b_raised = True

    assert a_raised and b_raised, "expected both portfolios' writes to hit the injected failure"
    monkeypatch.undo()

    resp_b = client.post(
        f"/api/v1/portfolios/{pid_b}/transactions",
        json={
            "transaction_type": "buy",
            "occurred_at": "2024-01-02T00:00:00Z",
            "currency_code": "USD",
            "instrument": INSTRUMENT,
            "quantity": "5",
            "unit_price": "10",
        },
    )
    assert resp_b.status_code == 201, (
        f"portfolio B's lock was affected by portfolio A's failure: {resp_b.status_code}"
    )
