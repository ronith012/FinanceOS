from datetime import datetime, timezone
from decimal import Decimal

from financeos.domain.ledger import InstrumentPosition
from financeos.domain.valuator import PriceObservation, select_latest_price, value_position


def _obs(oid, when, price, currency="USD"):
    return PriceObservation(observation_id=oid, instrument_id="syna", observed_at=when, price=Decimal(price), currency_code=currency)


def test_select_latest_price_never_future():
    observations = [_obs("a", "2024-01-01T00:00:00Z", 10), _obs("b", "2024-03-31T00:00:00Z", 20)]
    as_of = datetime(2024, 2, 1, tzinfo=timezone.utc)
    selected = select_latest_price(observations, as_of)
    assert selected.observation_id == "a"


def test_known_answer_valuation():
    """Mirrors fixtures/synthetic/README.md's documented valuation answer."""
    position = InstrumentPosition(quantity=Decimal(100), cost_basis=Decimal(5500))
    observations = [_obs("p1", "2024-03-31T00:00:00Z", 75)]
    as_of = datetime(2024, 3, 31, tzinfo=timezone.utc)
    item = value_position("syna", position, "USD", observations, as_of)
    assert item.status == "valued"
    assert item.market_value == Decimal(7500)
    assert item.unrealized_pnl == Decimal(2000)


def test_missing_price_status():
    position = InstrumentPosition(quantity=Decimal(10), cost_basis=Decimal(100))
    as_of = datetime(2024, 3, 31, tzinfo=timezone.utc)
    item = value_position("syna", position, "USD", [], as_of)
    assert item.status == "missing_price"
    assert item.market_value is None


def test_currency_mismatch_status():
    position = InstrumentPosition(quantity=Decimal(10), cost_basis=Decimal(100))
    observations = [_obs("p1", "2024-03-31T00:00:00Z", 75, currency="EUR")]
    as_of = datetime(2024, 3, 31, tzinfo=timezone.utc)
    item = value_position("syna", position, "USD", observations, as_of)
    assert item.status == "currency_mismatch"


def test_stale_flag():
    position = InstrumentPosition(quantity=Decimal(10), cost_basis=Decimal(100))
    observations = [_obs("p1", "2024-01-01T00:00:00Z", 75)]
    as_of = datetime(2024, 3, 31, tzinfo=timezone.utc)
    item = value_position("syna", position, "USD", observations, as_of, stale_days=7)
    assert item.is_stale is True
