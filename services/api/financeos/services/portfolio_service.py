"""Portfolio ledger, pricing, and valuation service (FOS-040..045,
05-data-rules.md #7, 04-api-contracts.md #3)."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.engine import Engine

from ..domain.decimal_rules import canonical_decimal_str, parse_decimal
from ..domain.ledger import LedgerError, LedgerTransaction, replay
from ..domain.valuator import DEFAULT_STALE_DAYS, PriceObservation, is_partial, value_position
from ..errors import ConflictError, NotFoundError, ValidationErrorApp
from ..ids import new_id, utc_now_iso
from ..persistence.schema import (
    portfolio,
    portfolio_instrument,
    portfolio_price_observation,
    portfolio_transaction,
    portfolio_valuation_item,
    portfolio_valuation_run,
)

VALUATION_VERSION = "valuation-v1"


class PortfolioService:
    def __init__(self, engine: Engine):
        self.engine = engine

    def create_portfolio(self, workspace_id: str, name: str, base_currency: str) -> dict:
        if len(base_currency) != 3:
            raise ValidationErrorApp("base_currency must be a 3-letter ISO code")
        now = utc_now_iso()
        row = {
            "id": new_id(),
            "workspace_id": workspace_id,
            "name": name,
            "base_currency": base_currency.upper(),
            "created_at": now,
            "updated_at": now,
            "archived_at": None,
        }
        with self.engine.begin() as conn:
            conn.execute(portfolio.insert().values(**row))
        return row

    def list_portfolios(self, workspace_id: str) -> list[dict]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(portfolio).where(portfolio.c.workspace_id == workspace_id)).mappings().all()
        return [dict(r) for r in rows]

    def get_portfolio(self, portfolio_id: str) -> dict:
        with self.engine.connect() as conn:
            row = conn.execute(select(portfolio).where(portfolio.c.id == portfolio_id)).mappings().first()
        if row is None:
            raise NotFoundError(f"portfolio '{portfolio_id}' not found")
        return dict(row)

    def get_or_create_instrument(self, workspace_id: str, instrument: dict) -> str:
        with self.engine.begin() as conn:
            existing = None
            if instrument.get("exchange"):
                existing = conn.execute(
                    select(portfolio_instrument).where(
                        portfolio_instrument.c.workspace_id == workspace_id,
                        portfolio_instrument.c.symbol == instrument["symbol"],
                        portfolio_instrument.c.exchange == instrument.get("exchange"),
                    )
                ).mappings().first()
            if existing:
                return existing["id"]
            instrument_id = new_id()
            conn.execute(
                portfolio_instrument.insert().values(
                    id=instrument_id,
                    workspace_id=workspace_id,
                    display_name=instrument["display_name"],
                    symbol=instrument["symbol"],
                    exchange=instrument.get("exchange"),
                    asset_type=instrument["asset_type"],
                    quote_currency=instrument["quote_currency"].upper(),
                    identifier_namespace=instrument.get("identifier_namespace"),
                    identifier_value=instrument.get("identifier_value"),
                    created_at=utc_now_iso(),
                )
            )
        return instrument_id

    def add_transaction(self, portfolio_id: str, payload: dict) -> dict:
        txn_type = payload["transaction_type"]
        currency_code = payload["currency_code"].upper()
        fee_amount = parse_decimal(payload.get("fee_amount", "0"))

        instrument_id = None
        quantity = None
        unit_price = None
        cash_amount = None

        if txn_type in ("buy", "sell"):
            instrument = payload.get("instrument")
            if instrument is None:
                raise ValidationErrorApp(f"{txn_type} requires an instrument")
            portfolio_row = self.get_portfolio(portfolio_id)
            instrument_id = self.get_or_create_instrument(portfolio_row["workspace_id"], instrument)
            if instrument["quote_currency"].upper() != currency_code:
                raise ValidationErrorApp("transaction currency must equal instrument quote currency")
            quantity = parse_decimal(payload["quantity"])
            unit_price = parse_decimal(payload["unit_price"])
            if quantity <= 0:
                raise ValidationErrorApp("quantity must be positive")
            if unit_price < 0:
                raise ValidationErrorApp("unit_price must be nonnegative")
        elif txn_type in ("deposit", "withdrawal", "dividend", "fee"):
            cash_amount = parse_decimal(payload["cash_amount"])
        else:
            raise ValidationErrorApp(f"unknown transaction_type '{txn_type}'")

        # Validate against the full existing ledger before persisting, so an
        # oversell is rejected before any row is written.
        existing = self.list_transactions(portfolio_id)
        candidate = LedgerTransaction(
            transaction_id="pending",
            transaction_type=txn_type,
            occurred_at=payload["occurred_at"],
            currency_code=currency_code,
            instrument_id=instrument_id,
            quantity=quantity,
            unit_price=unit_price,
            cash_amount=cash_amount,
            fee_amount=fee_amount,
        )
        ordered = _to_ledger_transactions(existing) + [candidate]
        ordered.sort(key=lambda t: (t.occurred_at, t.transaction_id == "pending"))
        try:
            replay(ordered)
        except LedgerError as exc:
            raise ConflictError(str(exc), {"code": exc.code}) from exc

        txn_id = new_id()
        row = {
            "id": txn_id,
            "portfolio_id": portfolio_id,
            "instrument_id": instrument_id,
            "source_file_id": None,
            "source_record_id": payload.get("source_record_id"),
            "transaction_type": txn_type,
            "occurred_at": payload["occurred_at"],
            "quantity": canonical_decimal_str(quantity) if quantity is not None else None,
            "unit_price": canonical_decimal_str(unit_price) if unit_price is not None else None,
            "cash_amount": canonical_decimal_str(cash_amount) if cash_amount is not None else None,
            "fee_amount": canonical_decimal_str(fee_amount),
            "currency_code": currency_code,
            "external_reference": payload.get("external_reference"),
            "notes": payload.get("notes"),
            "created_at": utc_now_iso(),
        }
        with self.engine.begin() as conn:
            conn.execute(portfolio_transaction.insert().values(**row))
        return row

    def list_transactions(self, portfolio_id: str) -> list[dict]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(portfolio_transaction)
                .where(portfolio_transaction.c.portfolio_id == portfolio_id)
                .order_by(portfolio_transaction.c.occurred_at, portfolio_transaction.c.id)
            ).mappings().all()
        return [dict(r) for r in rows]

    def positions(self, portfolio_id: str) -> dict:
        transactions = self.list_transactions(portfolio_id)
        ledger_txns = _to_ledger_transactions(transactions)
        state = replay(ledger_txns)

        with self.engine.connect() as conn:
            instrument_ids = list(state.positions_by_instrument.keys())
            instruments = {}
            if instrument_ids:
                rows = conn.execute(
                    select(portfolio_instrument).where(portfolio_instrument.c.id.in_(instrument_ids))
                ).mappings().all()
                instruments = {r["id"]: dict(r) for r in rows}

        positions_out = []
        for instrument_id, pos in state.positions_by_instrument.items():
            instrument = instruments.get(instrument_id, {})
            positions_out.append(
                {
                    "instrument_id": instrument_id,
                    "symbol": instrument.get("symbol"),
                    "display_name": instrument.get("display_name"),
                    "quote_currency": instrument.get("quote_currency"),
                    "quantity": canonical_decimal_str(pos.quantity),
                    "cost_basis": canonical_decimal_str(pos.cost_basis),
                    "realized_pnl": canonical_decimal_str(pos.realized_pnl),
                }
            )
        cash_out = {
            currency: canonical_decimal_str(amount) for currency, amount in state.cash_by_currency.items()
        }
        return {"positions": positions_out, "cash": cash_out}

    def add_price(self, instrument_id: str, payload: dict) -> dict:
        price = parse_decimal(payload["price"])
        if price < 0:
            raise ValidationErrorApp("price must be nonnegative")
        row = {
            "id": new_id(),
            "instrument_id": instrument_id,
            "source_file_id": None,
            "source_record_id": payload.get("source_record_id"),
            "observed_at": payload["observed_at"],
            "price": canonical_decimal_str(price),
            "currency_code": payload["currency_code"].upper(),
            "price_type": payload.get("price_type", "manual"),
            "created_at": utc_now_iso(),
        }
        with self.engine.begin() as conn:
            conn.execute(portfolio_price_observation.insert().values(**row))
        return row

    def create_valuation(self, portfolio_id: str, as_of: str, stale_days: int = DEFAULT_STALE_DAYS) -> dict:
        portfolio_row = self.get_portfolio(portfolio_id)
        pos = self.positions(portfolio_id)
        as_of_dt = datetime.fromisoformat(as_of.replace("Z", "+00:00"))

        with self.engine.connect() as conn:
            all_obs_rows = conn.execute(
                select(portfolio_price_observation).where(
                    portfolio_price_observation.c.instrument_id.in_(
                        [p["instrument_id"] for p in pos["positions"]]
                    )
                )
            ).mappings().all() if pos["positions"] else []
        obs_by_instrument: dict[str, list[PriceObservation]] = {}
        for row in all_obs_rows:
            obs_by_instrument.setdefault(row["instrument_id"], []).append(
                PriceObservation(
                    observation_id=row["id"],
                    instrument_id=row["instrument_id"],
                    observed_at=row["observed_at"],
                    price=Decimal(row["price"]),
                    currency_code=row["currency_code"],
                )
            )

        items = []
        for p in pos["positions"]:
            from ..domain.ledger import InstrumentPosition

            position = InstrumentPosition(
                quantity=Decimal(p["quantity"]), cost_basis=Decimal(p["cost_basis"])
            )
            item = value_position(
                p["instrument_id"],
                position,
                p["quote_currency"],
                obs_by_instrument.get(p["instrument_id"], []),
                as_of_dt,
                stale_days=stale_days,
            )
            items.append(item)

        status = "partial" if is_partial(items) else "complete"
        run_id = new_id()
        with self.engine.begin() as conn:
            conn.execute(
                portfolio_valuation_run.insert().values(
                    id=run_id,
                    portfolio_id=portfolio_id,
                    as_of=as_of,
                    base_currency=portfolio_row["base_currency"],
                    fx_policy="same_currency_only",
                    calculation_version=VALUATION_VERSION,
                    status=status,
                    created_at=utc_now_iso(),
                )
            )
            for item in items:
                conn.execute(
                    portfolio_valuation_item.insert().values(
                        id=new_id(),
                        valuation_run_id=run_id,
                        instrument_id=item.instrument_id,
                        quantity=canonical_decimal_str(item.quantity),
                        cost_basis=canonical_decimal_str(item.cost_basis) if item.cost_basis is not None else None,
                        market_price=canonical_decimal_str(item.market_price) if item.market_price is not None else None,
                        market_value=canonical_decimal_str(item.market_value) if item.market_value is not None else None,
                        unrealized_pnl=canonical_decimal_str(item.unrealized_pnl) if item.unrealized_pnl is not None else None,
                        currency_code=item.currency_code,
                        price_observation_id=item.price_observation_id,
                        status=item.status,
                    )
                )
        return {"valuation_run_id": run_id, "status": status, "as_of": as_of}

    def get_valuation(self, valuation_run_id: str) -> dict:
        with self.engine.connect() as conn:
            run = conn.execute(
                select(portfolio_valuation_run).where(portfolio_valuation_run.c.id == valuation_run_id)
            ).mappings().first()
            if run is None:
                raise NotFoundError(f"valuation run '{valuation_run_id}' not found")
            items = conn.execute(
                select(portfolio_valuation_item).where(
                    portfolio_valuation_item.c.valuation_run_id == valuation_run_id
                )
            ).mappings().all()
        return {**dict(run), "items": [dict(i) for i in items]}


def _to_ledger_transactions(rows: list[dict]) -> list[LedgerTransaction]:
    return [
        LedgerTransaction(
            transaction_id=r["id"],
            transaction_type=r["transaction_type"],
            occurred_at=r["occurred_at"],
            currency_code=r["currency_code"],
            instrument_id=r["instrument_id"],
            quantity=Decimal(r["quantity"]) if r["quantity"] is not None else None,
            unit_price=Decimal(r["unit_price"]) if r["unit_price"] is not None else None,
            cash_amount=Decimal(r["cash_amount"]) if r["cash_amount"] is not None else None,
            fee_amount=Decimal(r["fee_amount"]) if r["fee_amount"] is not None else Decimal(0),
        )
        for r in rows
    ]
