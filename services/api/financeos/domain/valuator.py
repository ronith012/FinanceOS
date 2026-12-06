"""PortfolioValuator.value(portfolio, as_of, prices) -> valuation
(05-data-rules.md #7, 02-architecture.md #5). Deterministic latest-at-or-
before price selection, per-currency outputs, explicit missing/stale/
mismatched statuses. No FX conversion exists in this module.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext

from .decimal_rules import decimal_context
from .ledger import InstrumentPosition

DEFAULT_STALE_DAYS = 7


@dataclass
class PriceObservation:
    observation_id: str
    instrument_id: str
    observed_at: str  # ISO UTC instant
    price: Decimal
    currency_code: str


@dataclass
class ValuationItem:
    instrument_id: str
    quantity: Decimal
    cost_basis: Decimal | None
    currency_code: str
    status: str  # 'valued' | 'missing_price' | 'currency_mismatch'
    market_price: Decimal | None = None
    market_value: Decimal | None = None
    unrealized_pnl: Decimal | None = None
    price_observation_id: str | None = None
    is_stale: bool = False
    price_observed_at: str | None = None


def select_latest_price(
    observations: list[PriceObservation], as_of: datetime
) -> PriceObservation | None:
    """Latest observation at or before `as_of`. Never a future price."""
    eligible = [
        obs for obs in observations
        if datetime.fromisoformat(obs.observed_at.replace("Z", "+00:00")) <= as_of
    ]
    if not eligible:
        return None
    return max(eligible, key=lambda o: o.observed_at)


def value_position(
    instrument_id: str,
    position: InstrumentPosition,
    quote_currency: str,
    observations: list[PriceObservation],
    as_of: datetime,
    stale_days: int = DEFAULT_STALE_DAYS,
) -> ValuationItem:
    if position.quantity == 0:
        return ValuationItem(
            instrument_id=instrument_id,
            quantity=position.quantity,
            cost_basis=position.cost_basis,
            currency_code=quote_currency,
            status="valued",
            market_value=Decimal(0),
            unrealized_pnl=Decimal(0),
        )

    price_obs = select_latest_price(observations, as_of)
    if price_obs is None:
        return ValuationItem(
            instrument_id=instrument_id,
            quantity=position.quantity,
            cost_basis=position.cost_basis,
            currency_code=quote_currency,
            status="missing_price",
        )
    if price_obs.currency_code != quote_currency:
        return ValuationItem(
            instrument_id=instrument_id,
            quantity=position.quantity,
            cost_basis=position.cost_basis,
            currency_code=quote_currency,
            status="currency_mismatch",
        )

    with localcontext(decimal_context()):
        market_value = position.quantity * price_obs.price
        unrealized = market_value - position.cost_basis

    observed_dt = datetime.fromisoformat(price_obs.observed_at.replace("Z", "+00:00"))
    is_stale = (as_of - observed_dt) > timedelta(days=stale_days)

    return ValuationItem(
        instrument_id=instrument_id,
        quantity=position.quantity,
        cost_basis=position.cost_basis,
        currency_code=quote_currency,
        status="valued",
        market_price=price_obs.price,
        market_value=market_value,
        unrealized_pnl=unrealized,
        price_observation_id=price_obs.observation_id,
        is_stale=is_stale,
        price_observed_at=price_obs.observed_at,
    )


def is_partial(items: list[ValuationItem]) -> bool:
    return any(item.status != "valued" for item in items if item.quantity != 0)
