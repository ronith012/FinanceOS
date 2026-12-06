"""PortfolioLedger.apply(transaction, prior_state) -> state_delta
(05-data-rules.md #7, 02-architecture.md #5). Pure Decimal-based posting
rules. This is a tracking convention, not tax-lot accounting or tax advice.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, localcontext

from .decimal_rules import decimal_context, safe_divide

TRANSACTION_TYPES = {"buy", "sell", "deposit", "withdrawal", "dividend", "fee"}


class LedgerError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class LedgerTransaction:
    transaction_id: str
    transaction_type: str
    occurred_at: str  # ISO instant, used only for ordering by caller
    currency_code: str
    instrument_id: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    cash_amount: Decimal | None = None
    fee_amount: Decimal = Decimal(0)


@dataclass
class InstrumentPosition:
    quantity: Decimal = Decimal(0)
    cost_basis: Decimal = Decimal(0)  # remaining weighted-average basis, in instrument currency
    realized_pnl: Decimal = Decimal(0)


@dataclass
class LedgerState:
    cash_by_currency: dict[str, Decimal] = field(default_factory=dict)
    positions_by_instrument: dict[str, InstrumentPosition] = field(default_factory=dict)

    def cash(self, currency: str) -> Decimal:
        return self.cash_by_currency.get(currency, Decimal(0))

    def position(self, instrument_id: str) -> InstrumentPosition:
        return self.positions_by_instrument.setdefault(instrument_id, InstrumentPosition())


def apply_transaction(state: LedgerState, txn: LedgerTransaction) -> LedgerState:
    """Applies one transaction to a mutable LedgerState and returns it,
    enforcing the posting rules exactly. Raises LedgerError on an oversell."""
    if txn.transaction_type not in TRANSACTION_TYPES:
        raise LedgerError("INVALID_TRANSACTION_TYPE", f"unknown transaction_type '{txn.transaction_type}'")

    with localcontext(decimal_context()):
        if txn.transaction_type == "buy":
            if txn.instrument_id is None or txn.quantity is None or txn.unit_price is None:
                raise LedgerError("VALIDATION_ERROR", "buy requires instrument, quantity, and unit_price")
            if txn.quantity <= 0:
                raise LedgerError("VALIDATION_ERROR", "buy quantity must be positive")
            if txn.unit_price < 0:
                raise LedgerError("VALIDATION_ERROR", "buy unit_price must be nonnegative")
            notional = txn.quantity * txn.unit_price
            cash_delta = -(notional + txn.fee_amount)
            state.cash_by_currency[txn.currency_code] = state.cash(txn.currency_code) + cash_delta
            pos = state.position(txn.instrument_id)
            pos.quantity += txn.quantity
            pos.cost_basis += notional + txn.fee_amount

        elif txn.transaction_type == "sell":
            if txn.instrument_id is None or txn.quantity is None or txn.unit_price is None:
                raise LedgerError("VALIDATION_ERROR", "sell requires instrument, quantity, and unit_price")
            if txn.quantity <= 0:
                raise LedgerError("VALIDATION_ERROR", "sell quantity must be positive")
            if txn.unit_price < 0:
                raise LedgerError("VALIDATION_ERROR", "sell unit_price must be nonnegative")
            pos = state.position(txn.instrument_id)
            if txn.quantity > pos.quantity:
                raise LedgerError(
                    "OVERSELL_REJECTED",
                    f"sell quantity {txn.quantity} exceeds held quantity {pos.quantity}",
                )
            avg_cost_per_unit = safe_divide(pos.cost_basis, pos.quantity) if pos.quantity != 0 else Decimal(0)
            removed_basis = (avg_cost_per_unit or Decimal(0)) * txn.quantity
            proceeds = txn.quantity * txn.unit_price
            realized = proceeds - txn.fee_amount - removed_basis
            cash_delta = proceeds - txn.fee_amount
            state.cash_by_currency[txn.currency_code] = state.cash(txn.currency_code) + cash_delta
            pos.quantity -= txn.quantity
            pos.cost_basis -= removed_basis
            pos.realized_pnl += realized

        elif txn.transaction_type in ("deposit", "dividend"):
            if txn.cash_amount is None:
                raise LedgerError("VALIDATION_ERROR", f"{txn.transaction_type} requires cash_amount")
            state.cash_by_currency[txn.currency_code] = state.cash(txn.currency_code) + txn.cash_amount

        elif txn.transaction_type in ("withdrawal", "fee"):
            if txn.cash_amount is None:
                raise LedgerError("VALIDATION_ERROR", f"{txn.transaction_type} requires cash_amount")
            state.cash_by_currency[txn.currency_code] = state.cash(txn.currency_code) - txn.cash_amount

    return state


def replay(transactions: list[LedgerTransaction]) -> LedgerState:
    """Applies an ordered list of transactions from a fresh state. Caller is
    responsible for ordering by occurred_at then id for determinism."""
    state = LedgerState()
    for txn in transactions:
        apply_transaction(state, txn)
    return state
