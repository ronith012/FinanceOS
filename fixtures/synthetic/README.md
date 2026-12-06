# Synthetic fixtures

Every file in this directory is **synthetic**: fabricated company names,
fabricated instrument symbols, and round numbers chosen for exact-decimal
test arithmetic. None of it refers to a real company, account, or market
price. Fixtures are consumed by `tests/unit` and `tests/integration` as a
known-answer regression suite (FOS-012, FOS-045).

## `company_revenue.csv`

Two synthetic companies, two quarters, two different currencies (USD and
EUR) so that currency-isolation rules are exercised. Known answers, grouped
by `(company, currency)`:

| Group | sum | mean | count |
|---|---|---|---|
| Acme Synthetic Corp / USD | 2200000 | 1100000 | 2 |
| Globex Synthetic Inc / EUR | 1200000 | 600000 | 2 |

A currency-unaware `sum` over the whole `revenue` column (ungrouped) MUST be
rejected with `UNIT_MISMATCH` because USD and EUR values are present.

Grouped by `company` with `period` as the period field, `change_absolute`
and `change_percent` have known answers:

| Group | Q1 -> Q2 change_absolute | change_percent |
|---|---|---|
| Acme Synthetic Corp | 200000 | 20.0 |
| Globex Synthetic Inc | 200000 | 40.0 |

(Q1 itself is always the first period in its group, so its `change_*`
result is null — there is no prior period to compare against.)

## `company_margin.csv`

Same two synthetic companies/periods/currencies as `company_revenue.csv`,
with a second numeric column `cost` so `margin_percent` and `ratio` can be
computed per row (`revenue` as numerator, `cost` as denominator). Known
answers:

| Row | margin_percent (revenue/cost × 100) | ratio (revenue/cost) |
|---|---|---|
| Acme / 2024-Q1 | 125 | 1.25 |
| Acme / 2024-Q2 | null, issue `ZERO_DENOMINATOR` (`cost` is 0) | same |
| Globex / 2024-Q1 | 200 | 2 |
| Globex / 2024-Q2 | 200 | 2 |

## `portfolio_transactions.csv` + `portfolio_prices.csv`

One synthetic portfolio, one synthetic instrument `SYNA` (fictional
exchange `SYNX`), quote currency USD, fees set to zero so every
intermediate weighted-average-cost figure is an exact decimal (no repeating
fractions) and the known answers below can be asserted exactly:

| Step | Cash (USD) | Quantity | Cost basis | Realized P&L |
|---|---|---|---|---|
| deposit 20000 | 20000 | 0 | 0 | 0 |
| buy 100 @ 50 | 15000 | 100 | 5000 | 0 |
| buy 100 @ 60 | 9000 | 200 | 11000 | 0 |
| sell 100 @ 70 | 16000 | 100 | 5500 | 1500 |
| dividend 50 | 16050 | 100 | 5500 | 1500 |

Valuation as of 2024-03-31T00:00:00Z using the price observation `SYNA @ 75
USD` on 2024-03-31: market value `7500`, unrealized P&L `2000`.
