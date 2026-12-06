"""Golden journey: sample dataset -> import -> inspect -> metric -> trace
provenance, plus the portfolio ledger/valuation journey
(06-security-testing.md UI/E2E section, adapted to API-level coverage)."""
import io
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "synthetic"


def _create_workspace(client):
    resp = client.post("/api/v1/workspaces", json={"name": "Synthetic Sample", "synthetic": True})
    assert resp.status_code == 201
    return resp.json()["id"]


def test_health_requires_no_auth(client):
    client.headers.pop("Authorization")
    resp = client.get("/health")
    assert resp.status_code == 200


def test_capabilities_requires_auth(client):
    client.headers.pop("Authorization")
    resp = client.get("/api/v1/capabilities")
    assert resp.status_code == 401


def test_import_commit_browse_provenance_and_metric(client):
    wid = _create_workspace(client)
    csv_bytes = (FIXTURES / "company_revenue.csv").read_bytes()

    preview = client.post(
        f"/api/v1/workspaces/{wid}/imports/preview",
        files={"file": ("company_revenue.csv", io.BytesIO(csv_bytes), "text/csv")},
        data={"file_format": "csv"},
    )
    assert preview.status_code == 200
    import_id = preview.json()["import_id"]
    assert preview.json()["estimated_record_count"] == 4

    validate = client.post(
        f"/api/v1/workspaces/{wid}/imports/{import_id}/validate",
        json={
            "dataset_name": "Synthetic revenue",
            "fields": [
                {"source_name": "company", "semantic_type": "text"},
                {
                    "source_name": "revenue",
                    "semantic_type": "currency_amount",
                    "currency_code": None,
                },
                {"source_name": "period", "semantic_type": "text"},
                {"source_name": "currency", "semantic_type": "text"},
            ],
        },
    )
    assert validate.status_code == 200
    body = validate.json()
    # currency_code is not supplied per-field in this fixture (it is a data
    # column, not import metadata), so each row is flagged CURRENCY_MISSING.
    assert any(i["code"] == "CURRENCY_MISSING" for i in body["issues"])

    # Re-validate supplying an explicit currency so the commit path is clean;
    # a real UI would let the user choose this in the mapping step.
    validate2 = client.post(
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
    assert validate2.status_code == 200
    assert validate2.json()["invalid"] == 0

    commit = client.post(
        f"/api/v1/workspaces/{wid}/imports/{import_id}/commit",
        json={"accept_mode": "all_or_nothing"},
    )
    assert commit.status_code == 201
    dataset_id = commit.json()["dataset_id"]
    assert commit.json()["row_count"] == 4

    dataset_detail = client.get(f"/api/v1/datasets/{dataset_id}")
    assert dataset_detail.status_code == 200
    fields = {f["display_name"]: f["id"] for f in dataset_detail.json()["fields"]}

    records = client.get(f"/api/v1/datasets/{dataset_id}/records")
    assert records.status_code == 200
    assert len(records.json()["items"]) == 4
    record_id = records.json()["items"][0]["record_id"]

    provenance = client.get(f"/api/v1/records/{record_id}/provenance")
    assert provenance.status_code == 200
    assert provenance.json()["raw_values"]

    # Known-answer metric: sum grouped by company+currency text field is not
    # directly groupable by two fields via this endpoint's single list, so
    # group by company only, which still separates Acme (USD) and Globex
    # (EUR) because they never share a company value.
    run = client.post(
        f"/api/v1/workspaces/{wid}/analysis-runs",
        json={
            "metric_id": "sum",
            "value_field_id": fields["revenue"],
            "group_by_field_ids": [fields["company"]],
        },
    )
    assert run.status_code == 201
    results = {r["dimension_key"]: r for r in run.json()["results"]}
    acme = next(v for k, v in results.items() if "Acme" in k)
    globex = next(v for k, v in results.items() if "Globex" in k)
    assert acme["value"] == "2200000"
    assert globex["value"] == "1200000"


def test_period_change_metrics_known_answer(client):
    wid = _create_workspace(client)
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
        f"/api/v1/workspaces/{wid}/imports/{import_id}/commit",
        json={"accept_mode": "all_or_nothing"},
    )
    dataset_id = commit.json()["dataset_id"]
    fields = {f["display_name"]: f["id"] for f in client.get(f"/api/v1/datasets/{dataset_id}").json()["fields"]}

    run = client.post(
        f"/api/v1/workspaces/{wid}/analysis-runs",
        json={
            "metric_id": "change_percent",
            "value_field_id": fields["revenue"],
            "period_field_id": fields["period"],
            "group_by_field_ids": [fields["company"]],
        },
    )
    assert run.status_code == 201, run.text
    results = run.json()["results"]
    acme_q2 = next(r for r in results if "Acme" in r["dimension_key"] and "Q2" in r["dimension_key"])
    globex_q2 = next(r for r in results if "Globex" in r["dimension_key"] and "Q2" in r["dimension_key"])
    acme_q1 = next(r for r in results if "Acme" in r["dimension_key"] and "Q1" in r["dimension_key"])
    assert acme_q2["value"] == "20.0"
    assert globex_q2["value"] == "40.0"
    assert acme_q1["value"] is None  # first period in its group has no prior value

    run_abs = client.post(
        f"/api/v1/workspaces/{wid}/analysis-runs",
        json={
            "metric_id": "change_absolute",
            "value_field_id": fields["revenue"],
            "period_field_id": fields["period"],
            "group_by_field_ids": [fields["company"]],
        },
    )
    assert run_abs.status_code == 201
    abs_results = {r["dimension_key"]: r for r in run_abs.json()["results"]}
    acme_abs_q2 = next(v for k, v in abs_results.items() if "Acme" in k and "Q2" in k)
    assert acme_abs_q2["value"] == "200000"


def test_margin_and_ratio_known_answer(client):
    wid = _create_workspace(client)
    csv_bytes = (FIXTURES / "company_margin.csv").read_bytes()

    preview = client.post(
        f"/api/v1/workspaces/{wid}/imports/preview",
        files={"file": ("company_margin.csv", io.BytesIO(csv_bytes), "text/csv")},
        data={"file_format": "csv"},
    )
    import_id = preview.json()["import_id"]
    client.post(
        f"/api/v1/workspaces/{wid}/imports/{import_id}/validate",
        json={
            "dataset_name": "Synthetic margin",
            "fields": [
                {"source_name": "company", "semantic_type": "text"},
                {"source_name": "period", "semantic_type": "text"},
                {"source_name": "revenue", "semantic_type": "decimal"},
                {"source_name": "cost", "semantic_type": "decimal"},
                {"source_name": "currency", "semantic_type": "text"},
            ],
        },
    )
    commit = client.post(
        f"/api/v1/workspaces/{wid}/imports/{import_id}/commit",
        json={"accept_mode": "all_or_nothing"},
    )
    dataset_id = commit.json()["dataset_id"]
    fields = {f["display_name"]: f["id"] for f in client.get(f"/api/v1/datasets/{dataset_id}").json()["fields"]}

    margin_run = client.post(
        f"/api/v1/workspaces/{wid}/analysis-runs",
        json={
            "metric_id": "margin_percent",
            "numerator_field_id": fields["revenue"],
            "denominator_field_id": fields["cost"],
            "group_by_field_ids": [fields["company"]],
        },
    )
    assert margin_run.status_code == 201, margin_run.text
    results = margin_run.json()["results"]
    assert len(results) == 4
    globex_results = [r for r in results if "Globex" in r["dimension_key"]]
    assert all(r["value"] == "200" for r in globex_results)
    acme_zero_cost = next(r for r in results if r["value"] is None)
    assert acme_zero_cost["issue_code"] == "ZERO_DENOMINATOR"

    ratio_run = client.post(
        f"/api/v1/workspaces/{wid}/analysis-runs",
        json={
            "metric_id": "ratio",
            "numerator_field_id": fields["revenue"],
            "denominator_field_id": fields["cost"],
        },
    )
    assert ratio_run.status_code == 201
    ratio_values = {r["value"] for r in ratio_run.json()["results"] if r["value"] is not None}
    assert "1.25" in ratio_values
    assert "2" in ratio_values


def test_portfolio_ledger_and_valuation_known_answer(client):
    wid = _create_workspace(client)
    portfolio = client.post(
        f"/api/v1/workspaces/{wid}/portfolios", json={"name": "Synthetic Portfolio", "base_currency": "USD"}
    )
    assert portfolio.status_code == 201
    pid = portfolio.json()["id"]

    instrument = {
        "display_name": "Synthetic Co A",
        "symbol": "SYNA",
        "exchange": "SYNX",
        "asset_type": "equity",
        "quote_currency": "USD",
    }

    steps = [
        {"transaction_type": "deposit", "occurred_at": "2024-01-01T00:00:00Z", "currency_code": "USD", "cash_amount": "20000"},
        {"transaction_type": "buy", "occurred_at": "2024-01-02T00:00:00Z", "currency_code": "USD", "instrument": instrument, "quantity": "100", "unit_price": "50"},
        {"transaction_type": "buy", "occurred_at": "2024-02-01T00:00:00Z", "currency_code": "USD", "instrument": instrument, "quantity": "100", "unit_price": "60"},
        {"transaction_type": "sell", "occurred_at": "2024-03-01T00:00:00Z", "currency_code": "USD", "instrument": instrument, "quantity": "100", "unit_price": "70"},
        {"transaction_type": "dividend", "occurred_at": "2024-03-15T00:00:00Z", "currency_code": "USD", "cash_amount": "50"},
    ]
    for step in steps:
        resp = client.post(f"/api/v1/portfolios/{pid}/transactions", json=step)
        assert resp.status_code == 201, resp.text

    positions = client.get(f"/api/v1/portfolios/{pid}/positions")
    assert positions.status_code == 200
    body = positions.json()
    assert body["cash"]["USD"] == "16050"
    pos = body["positions"][0]
    assert pos["quantity"] == "100"
    assert pos["cost_basis"] == "5500"
    assert pos["realized_pnl"] == "1500"

    instrument_id = pos["instrument_id"]
    price_resp = client.post(
        f"/api/v1/portfolio-instruments/{instrument_id}/prices",
        json={"observed_at": "2024-03-31T00:00:00Z", "price": "75", "currency_code": "USD"},
    )
    assert price_resp.status_code == 201

    valuation = client.post(f"/api/v1/portfolios/{pid}/valuations", json={"as_of": "2024-03-31T00:00:00Z"})
    assert valuation.status_code == 201
    vid = valuation.json()["valuation_run_id"]
    assert valuation.json()["status"] == "complete"

    detail = client.get(f"/api/v1/portfolio-valuations/{vid}")
    assert detail.status_code == 200
    item = detail.json()["items"][0]
    assert item["market_value"] == "7500"
    assert item["unrealized_pnl"] == "2000"
    assert item["status"] == "valued"


def test_oversell_rejected_via_api(client):
    wid = _create_workspace(client)
    portfolio = client.post(
        f"/api/v1/workspaces/{wid}/portfolios", json={"name": "P", "base_currency": "USD"}
    ).json()
    pid = portfolio["id"]
    instrument = {
        "display_name": "X", "symbol": "X", "exchange": "X", "asset_type": "equity", "quote_currency": "USD"
    }
    client.post(
        f"/api/v1/portfolios/{pid}/transactions",
        json={
            "transaction_type": "buy", "occurred_at": "2024-01-01T00:00:00Z", "currency_code": "USD",
            "instrument": instrument, "quantity": "10", "unit_price": "10",
        },
    )
    resp = client.post(
        f"/api/v1/portfolios/{pid}/transactions",
        json={
            "transaction_type": "sell", "occurred_at": "2024-01-02T00:00:00Z", "currency_code": "USD",
            "instrument": instrument, "quantity": "11", "unit_price": "10",
        },
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "CONFLICT"


def test_missing_bearer_token_rejected(client):
    client.headers["Authorization"] = "Bearer wrong-token"
    resp = client.get("/api/v1/workspaces")
    assert resp.status_code == 401
