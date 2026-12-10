"""Portfolio ledger, pricing, and valuation service (FOS-040..045,
05-data-rules.md #7, 04-api-contracts.md #3)."""
from __future__ import annotations

import threading
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.engine import Engine

from ..domain.decimal_rules import DecimalParseError, canonical_decimal_str, parse_decimal
from ..domain.ledger import LedgerError, LedgerTransaction, replay
from ..domain.valuator import DEFAULT_STALE_DAYS, PriceObservation, is_partial, value_position
from ..errors import ConflictError, NotFoundError, ValidationErrorApp
from ..ids import new_id, utc_now_iso
from ..persistence.schema import (
    dataset,
    dataset_record,
    normalized_value,
    portfolio,
    portfolio_instrument,
    portfolio_price_observation,
    portfolio_transaction,
    portfolio_valuation_item,
    portfolio_valuation_run,
)

TRANSACTION_TYPES = ("buy", "sell", "deposit", "withdrawal", "dividend", "fee")

VALUATION_VERSION = "valuation-v1"


class PortfolioService:
    def __init__(self, engine: Engine):
        self.engine = engine
        # Ledger writes validate a candidate transaction against a read of
        # the existing ledger, then persist it in a *separate* engine.begin()
        # block -- there is no DB-level lock spanning that read-validate-write
        # window, so concurrent writers to the same portfolio could each
        # validate against a stale pre-write snapshot and both pass an
        # oversell check that should only let one of them through. A
        # per-portfolio lock serializes that whole window; different
        # portfolios still write fully in parallel.
        self._portfolio_locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    def _get_portfolio_lock(self, portfolio_id: str) -> threading.Lock:
        with self._locks_guard:
            lock = self._portfolio_locks.get(portfolio_id)
            if lock is None:
                lock = threading.Lock()
                self._portfolio_locks[portfolio_id] = lock
            return lock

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
        # oversell is rejected before any row is written. The read, the
        # in-memory replay, and the write below must happen as one atomic
        # step per portfolio -- otherwise two concurrent sells could each
        # read the same pre-sell state, each pass replay(), and both insert.
        with self._get_portfolio_lock(portfolio_id):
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

    def _load_mapped_rows(self, dataset_id: str, field_mapping: dict[str, str | None]) -> list[dict]:
        """Join an already-committed, normalized dataset's accepted records
        onto caller-chosen keys via `field_mapping` (key -> dataset_field_id,
        or None if unmapped). Source-linked (04-api-contracts.md #3: "source
        row references remain attached"); reads normalized values only, so
        a currency/unit mismatch at import time already surfaced as a
        dataset validation issue before this import ever runs."""
        with self.engine.connect() as conn:
            if conn.execute(select(dataset.c.id).where(dataset.c.id == dataset_id)).first() is None:
                raise NotFoundError(f"dataset '{dataset_id}' not found")
            records = conn.execute(
                select(dataset_record)
                .where(dataset_record.c.dataset_id == dataset_id, dataset_record.c.accepted == 1)
                .order_by(dataset_record.c.source_record_number)
            ).mappings().all()
            out = []
            for r in records:
                by_field = {
                    n["field_id"]: n
                    for n in conn.execute(
                        select(normalized_value).where(normalized_value.c.record_id == r["id"])
                    ).mappings().all()
                }
                row: dict = {
                    "record_id": r["id"],
                    "source_record_locator": r["source_record_locator"],
                }
                for key, field_id in field_mapping.items():
                    nv = by_field.get(field_id) if field_id else None
                    row[key] = nv["value_text"] if nv is not None and nv["status"] == "valid" else None
                out.append(row)
        return out

    def import_transactions(
        self, portfolio_id: str, dataset_id: str, field_mapping: dict[str, str | None], accept_mode: str = "all_valid"
    ) -> dict:
        """Map an imported, normalized dataset's records into ledger
        transactions (FOS-041). Transactions are inherently order-dependent
        (oversell detection, weighted-average cost basis), so rows are
        processed in `occurred_at` order and validated against the ledger
        incrementally; a row that would make the ledger invalid is rejected
        on its own rather than aborting rows that already replay cleanly,
        unless `accept_mode='all_or_nothing'`, which rejects the whole
        import if any row is structurally or ledger invalid (matching the
        dataset import contract's `accept_mode` semantics)."""
        if accept_mode not in ("all_or_nothing", "all_valid"):
            raise ValidationErrorApp("accept_mode must be 'all_or_nothing' or 'all_valid'")
        required = ("transaction_type", "occurred_at", "currency_code")
        for key in required:
            if not field_mapping.get(key):
                raise ValidationErrorApp(f"transactions import requires a mapping for '{key}'")

        portfolio_row = self.get_portfolio(portfolio_id)
        rows = self._load_mapped_rows(dataset_id, field_mapping)

        issues: list[dict] = []
        candidates: list[tuple[LedgerTransaction, dict]] = []
        for row in rows:
            txn_type = (row.get("transaction_type") or "").strip().lower()
            occurred_at = row.get("occurred_at")
            currency_code = row.get("currency_code")

            def _issue(code: str, message: str) -> None:
                issues.append(
                    {
                        "source_record_id": row["record_id"],
                        "source_record_locator": row["source_record_locator"],
                        "code": code,
                        "message": message,
                    }
                )

            if txn_type not in TRANSACTION_TYPES:
                _issue("VALUE_INVALID", f"unknown transaction_type '{row.get('transaction_type')}'")
                continue
            if not occurred_at:
                _issue("REQUIRED_MISSING", "occurred_at is missing or invalid")
                continue
            if not currency_code:
                _issue("REQUIRED_MISSING", "currency_code is missing or invalid")
                continue

            try:
                fee_amount = parse_decimal(row.get("fee_amount") or "0")
                payload: dict = {
                    "transaction_type": txn_type,
                    "occurred_at": occurred_at,
                    "currency_code": currency_code,
                    "fee_amount": canonical_decimal_str(fee_amount),
                    "source_record_id": row["record_id"],
                }
                instrument_id = None
                quantity = unit_price = cash_amount = None
                if txn_type in ("buy", "sell"):
                    symbol = row.get("instrument_symbol")
                    if not symbol:
                        _issue("REQUIRED_MISSING", "instrument_symbol is missing for buy/sell")
                        continue
                    quantity = parse_decimal(row["quantity"]) if row.get("quantity") else None
                    unit_price = parse_decimal(row["unit_price"]) if row.get("unit_price") else None
                    if quantity is None or unit_price is None:
                        _issue("REQUIRED_MISSING", "quantity and unit_price are required for buy/sell")
                        continue
                    if quantity <= 0:
                        _issue("DECIMAL_INVALID", "quantity must be positive")
                        continue
                    if unit_price < 0:
                        _issue("DECIMAL_INVALID", "unit_price must be nonnegative")
                        continue
                    instrument = {
                        "display_name": row.get("instrument_display_name") or symbol,
                        "symbol": symbol,
                        "exchange": row.get("instrument_exchange"),
                        "asset_type": row.get("instrument_asset_type") or "equity",
                        "quote_currency": row.get("instrument_quote_currency") or currency_code,
                    }
                    if instrument["quote_currency"].upper() != currency_code.upper():
                        _issue("CURRENCY_MISMATCH", "transaction currency must equal instrument quote currency")
                        continue
                    instrument_id = self.get_or_create_instrument(portfolio_row["workspace_id"], instrument)
                    payload["instrument"] = instrument
                    payload["quantity"] = canonical_decimal_str(quantity)
                    payload["unit_price"] = canonical_decimal_str(unit_price)
                else:
                    cash_amount = parse_decimal(row["cash_amount"]) if row.get("cash_amount") else None
                    if cash_amount is None:
                        _issue("REQUIRED_MISSING", "cash_amount is required for cash transactions")
                        continue
                    payload["cash_amount"] = canonical_decimal_str(cash_amount)
            except DecimalParseError as exc:
                _issue("DECIMAL_INVALID", str(exc))
                continue

            candidate = LedgerTransaction(
                transaction_id=f"pending:{row['record_id']}",
                transaction_type=txn_type,
                occurred_at=occurred_at,
                currency_code=currency_code.upper(),
                instrument_id=instrument_id,
                quantity=quantity,
                unit_price=unit_price,
                cash_amount=cash_amount,
                fee_amount=fee_amount,
            )
            candidates.append((candidate, payload))

        candidates.sort(key=lambda c: c[0].occurred_at)

        if accept_mode == "all_or_nothing" and issues:
            raise ConflictError(
                "import has invalid rows; choose accept_mode='all_valid' or fix mappings",
                {"invalid": len(issues)},
            )

        # Same read-validate-write atomicity requirement as add_transaction:
        # a concurrent add_transaction or import_transactions call on this
        # portfolio must not interleave with this one.
        with self._get_portfolio_lock(portfolio_id):
            existing_ledger_txns = _to_ledger_transactions(self.list_transactions(portfolio_id))
            accepted: list[tuple[LedgerTransaction, dict]] = []
            for candidate, payload in candidates:
                trial = sorted(
                    existing_ledger_txns + [c for c, _ in accepted] + [candidate],
                    key=lambda t: (t.occurred_at, t.transaction_id),
                )
                try:
                    replay(trial)
                except LedgerError as exc:
                    if accept_mode == "all_or_nothing":
                        raise ConflictError(str(exc), {"code": exc.code}) from exc
                    issues.append(
                        {
                            "source_record_id": payload["source_record_id"],
                            "source_record_locator": next(
                                r["source_record_locator"]
                                for r in rows
                                if r["record_id"] == payload["source_record_id"]
                            ),
                            "code": exc.code,
                            "message": str(exc),
                        }
                    )
                    continue
                accepted.append((candidate, payload))

            now = utc_now_iso()
            imported_rows = []
            with self.engine.begin() as conn:
                for candidate, payload in accepted:
                    txn_id = new_id()
                    row_values = {
                        "id": txn_id,
                        "portfolio_id": portfolio_id,
                        "instrument_id": candidate.instrument_id,
                        "source_file_id": None,
                        "source_record_id": payload["source_record_id"],
                        "transaction_type": candidate.transaction_type,
                        "occurred_at": candidate.occurred_at,
                        "quantity": canonical_decimal_str(candidate.quantity)
                        if candidate.quantity is not None
                        else None,
                        "unit_price": canonical_decimal_str(candidate.unit_price)
                        if candidate.unit_price is not None
                        else None,
                        "cash_amount": canonical_decimal_str(candidate.cash_amount)
                        if candidate.cash_amount is not None
                        else None,
                        "fee_amount": canonical_decimal_str(candidate.fee_amount),
                        "currency_code": candidate.currency_code,
                        "external_reference": None,
                        "notes": None,
                        "created_at": now,
                    }
                    conn.execute(portfolio_transaction.insert().values(**row_values))
                    imported_rows.append(row_values)

        return {
            "imported_count": len(imported_rows),
            "rejected_count": len(issues),
            "issues": issues,
            "transactions": imported_rows,
        }

    def import_prices(
        self, portfolio_id: str, dataset_id: str, field_mapping: dict[str, str | None], accept_mode: str = "all_valid"
    ) -> dict:
        """Map an imported, normalized dataset's records into price
        observations (FOS-043). Unlike transactions, price rows have no
        ordering dependency on each other, so each row is validated
        independently."""
        if accept_mode not in ("all_or_nothing", "all_valid"):
            raise ValidationErrorApp("accept_mode must be 'all_or_nothing' or 'all_valid'")
        required = ("observed_at", "price", "currency_code", "instrument_symbol")
        for key in required:
            if not field_mapping.get(key):
                raise ValidationErrorApp(f"prices import requires a mapping for '{key}'")

        portfolio_row = self.get_portfolio(portfolio_id)
        rows = self._load_mapped_rows(dataset_id, field_mapping)

        issues: list[dict] = []
        accepted: list[dict] = []
        for row in rows:
            observed_at = row.get("observed_at")
            currency_code = row.get("currency_code")
            symbol = row.get("instrument_symbol")

            def _issue(code: str, message: str) -> None:
                issues.append(
                    {
                        "source_record_id": row["record_id"],
                        "source_record_locator": row["source_record_locator"],
                        "code": code,
                        "message": message,
                    }
                )

            if not observed_at:
                _issue("REQUIRED_MISSING", "observed_at is missing or invalid")
                continue
            if not currency_code:
                _issue("REQUIRED_MISSING", "currency_code is missing or invalid")
                continue
            if not symbol:
                _issue("REQUIRED_MISSING", "instrument_symbol is missing")
                continue
            if not row.get("price"):
                _issue("REQUIRED_MISSING", "price is missing or invalid")
                continue
            try:
                price = parse_decimal(row["price"])
            except DecimalParseError as exc:
                _issue("DECIMAL_INVALID", str(exc))
                continue
            if price < 0:
                _issue("DECIMAL_INVALID", "price must be nonnegative")
                continue

            instrument = {
                "display_name": row.get("instrument_display_name") or symbol,
                "symbol": symbol,
                "exchange": row.get("instrument_exchange"),
                "asset_type": row.get("instrument_asset_type") or "equity",
                "quote_currency": row.get("instrument_quote_currency") or currency_code,
            }
            instrument_id = self.get_or_create_instrument(portfolio_row["workspace_id"], instrument)
            accepted.append(
                {
                    "instrument_id": instrument_id,
                    "source_record_id": row["record_id"],
                    "observed_at": observed_at,
                    "price": canonical_decimal_str(price),
                    "currency_code": currency_code.upper(),
                }
            )

        if accept_mode == "all_or_nothing" and issues:
            raise ConflictError(
                "import has invalid rows; choose accept_mode='all_valid' or fix mappings",
                {"invalid": len(issues)},
            )

        now = utc_now_iso()
        imported_rows = []
        with self.engine.begin() as conn:
            for a in accepted:
                obs_row = {
                    "id": new_id(),
                    "instrument_id": a["instrument_id"],
                    "source_file_id": None,
                    "source_record_id": a["source_record_id"],
                    "observed_at": a["observed_at"],
                    "price": a["price"],
                    "currency_code": a["currency_code"],
                    "price_type": "other",
                    "created_at": now,
                }
                conn.execute(portfolio_price_observation.insert().values(**obs_row))
                imported_rows.append(obs_row)

        return {
            "imported_count": len(imported_rows),
            "rejected_count": len(issues),
            "issues": issues,
            "price_observations": imported_rows,
        }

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

    def list_valuations(self, portfolio_id: str) -> dict:
        self.get_portfolio(portfolio_id)
        with self.engine.connect() as conn:
            runs = conn.execute(
                select(portfolio_valuation_run)
                .where(portfolio_valuation_run.c.portfolio_id == portfolio_id)
                .order_by(portfolio_valuation_run.c.as_of)
            ).mappings().all()
            run_ids = [r["id"] for r in runs]
            items = (
                conn.execute(
                    select(portfolio_valuation_item).where(
                        portfolio_valuation_item.c.valuation_run_id.in_(run_ids)
                    )
                ).mappings().all()
                if run_ids
                else []
            )
        items_by_run: dict[str, list] = {}
        for item in items:
            items_by_run.setdefault(item["valuation_run_id"], []).append(item)

        runs_out = []
        for run in runs:
            totals: dict[str, Decimal] = {}
            for item in items_by_run.get(run["id"], []):
                if item["market_value"] is None:
                    continue
                totals[item["currency_code"]] = totals.get(
                    item["currency_code"], Decimal(0)
                ) + Decimal(item["market_value"])
            runs_out.append(
                {
                    "valuation_run_id": run["id"],
                    "as_of": run["as_of"],
                    "status": run["status"],
                    "totals": {c: canonical_decimal_str(v) for c, v in totals.items()},
                }
            )
        return {"items": runs_out}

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
