from decimal import Decimal

import pytest

from financeos.domain.ledger import LedgerError, LedgerTransaction, replay

INSTRUMENT = "syna"


def _txn(i, ttype, **kwargs):
    defaults = dict(
        transaction_id=f"t{i}",
        transaction_type=ttype,
        occurred_at=f"2024-01-{i:02d}T00:00:00Z",
        currency_code="USD",
        fee_amount=Decimal(0),
    )
    defaults.update(kwargs)
    return LedgerTransaction(**defaults)


def test_known_answer_portfolio_fixture():
    """Mirrors fixtures/synthetic/README.md's documented known answers."""
    txns = [
        _txn(1, "deposit", cash_amount=Decimal(20000)),
        _txn(2, "buy", instrument_id=INSTRUMENT, quantity=Decimal(100), unit_price=Decimal(50)),
        _txn(3, "buy", instrument_id=INSTRUMENT, quantity=Decimal(100), unit_price=Decimal(60)),
        _txn(4, "sell", instrument_id=INSTRUMENT, quantity=Decimal(100), unit_price=Decimal(70)),
        _txn(5, "dividend", cash_amount=Decimal(50)),
    ]
    state = replay(txns)
    assert state.cash("USD") == Decimal(16050)
    pos = state.position(INSTRUMENT)
    assert pos.quantity == Decimal(100)
    assert pos.cost_basis == Decimal(5500)
    assert pos.realized_pnl == Decimal(1500)


def test_oversell_rejected():
    txns = [
        _txn(1, "buy", instrument_id=INSTRUMENT, quantity=Decimal(10), unit_price=Decimal(10)),
        _txn(2, "sell", instrument_id=INSTRUMENT, quantity=Decimal(11), unit_price=Decimal(10)),
    ]
    with pytest.raises(LedgerError) as exc_info:
        replay(txns)
    assert exc_info.value.code == "OVERSELL_REJECTED"


def test_fee_reduces_cash_not_cost_basis():
    txns = [
        _txn(1, "buy", instrument_id=INSTRUMENT, quantity=Decimal(10), unit_price=Decimal(10), fee_amount=Decimal(1)),
        _txn(2, "fee", cash_amount=Decimal(5)),
    ]
    state = replay(txns)
    assert state.cash("USD") == Decimal(-106)  # -(100+1) - 5
    assert state.position(INSTRUMENT).cost_basis == Decimal(101)


def test_dividend_does_not_change_quantity_or_realized_pnl():
    txns = [
        _txn(1, "buy", instrument_id=INSTRUMENT, quantity=Decimal(10), unit_price=Decimal(10)),
        _txn(2, "dividend", cash_amount=Decimal(5)),
    ]
    state = replay(txns)
    pos = state.position(INSTRUMENT)
    assert pos.quantity == Decimal(10)
    assert pos.realized_pnl == Decimal(0)


def test_withdrawal_reduces_cash():
    txns = [_txn(1, "deposit", cash_amount=Decimal(100)), _txn(2, "withdrawal", cash_amount=Decimal(40))]
    state = replay(txns)
    assert state.cash("USD") == Decimal(60)


def test_currencies_are_isolated_per_bucket():
    txns = [
        _txn(1, "deposit", cash_amount=Decimal(100), currency_code="USD"),
        _txn(2, "deposit", cash_amount=Decimal(50), currency_code="EUR"),
    ]
    state = replay(txns)
    assert state.cash("USD") == Decimal(100)
    assert state.cash("EUR") == Decimal(50)
