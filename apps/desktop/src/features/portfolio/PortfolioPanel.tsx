import { useEffect, useState } from "react";
import { api, ApiConfig, ApiError } from "../../lib/api/client";

export function PortfolioPanel({ config, workspaceId }: { config: ApiConfig; workspaceId: string }) {
  const [portfolios, setPortfolios] = useState<any[]>([]);
  const [name, setName] = useState("");
  const [baseCurrency, setBaseCurrency] = useState("USD");
  const [selected, setSelected] = useState<string | null>(null);
  const [positions, setPositions] = useState<any | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [valuation, setValuation] = useState<any | null>(null);

  const [txnType, setTxnType] = useState("deposit");
  const [occurredAt, setOccurredAt] = useState("2024-01-01T00:00:00Z");
  const [currency, setCurrency] = useState("USD");
  const [cashAmount, setCashAmount] = useState("");
  const [symbol, setSymbol] = useState("");
  const [quantity, setQuantity] = useState("");
  const [unitPrice, setUnitPrice] = useState("");
  const [asOf, setAsOf] = useState("2024-01-01T00:00:00Z");
  const [priceValue, setPriceValue] = useState("");

  async function refresh() {
    const r = await api.listPortfolios(config, workspaceId).catch(() => ({ items: [] }));
    setPortfolios(r.items);
  }
  useEffect(() => {
    refresh();
  }, [workspaceId, config.baseUrl, config.token]);

  async function create() {
    try {
      const p = await api.createPortfolio(config, workspaceId, name, baseCurrency);
      setName("");
      await refresh();
      setSelected(p.id);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function loadPositions(pid: string) {
    setSelected(pid);
    try {
      setPositions(await api.getPositions(config, pid));
      setValuation(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function addTransaction() {
    if (!selected) return;
    try {
      const payload: any = {
        transaction_type: txnType,
        occurred_at: occurredAt,
        currency_code: currency,
      };
      if (txnType === "buy" || txnType === "sell") {
        payload.instrument = {
          display_name: symbol,
          symbol,
          exchange: null,
          asset_type: "equity",
          quote_currency: currency,
        };
        payload.quantity = quantity;
        payload.unit_price = unitPrice;
      } else {
        payload.cash_amount = cashAmount;
      }
      await api.addTransaction(config, selected, payload);
      await loadPositions(selected);
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    }
  }

  async function addPriceAndValue() {
    if (!selected || !positions?.positions?.length) return;
    try {
      const instrumentId = positions.positions[0].instrument_id;
      await api.addPrice(config, instrumentId, {
        observed_at: asOf,
        price: priceValue,
        currency_code: currency,
      });
      const v = await api.createValuation(config, selected, asOf);
      setValuation(await api.getValuation(config, v.valuation_run_id));
    } catch (e) {
      setError(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    }
  }

  return (
    <section>
      <h2>Portfolios</h2>
      {error && <p className="error">{error}</p>}
      <ul>
        {portfolios.map((p) => (
          <li key={p.id}>
            <button aria-current={p.id === selected} onClick={() => loadPositions(p.id)}>
              {p.name} ({p.base_currency})
            </button>
          </li>
        ))}
      </ul>
      <input placeholder="Portfolio name" value={name} onChange={(e) => setName(e.target.value)} />
      <input value={baseCurrency} onChange={(e) => setBaseCurrency(e.target.value.toUpperCase())} size={4} />
      <button onClick={create}>Create portfolio</button>

      {selected && (
        <>
          <h3>Add transaction</h3>
          <select value={txnType} onChange={(e) => setTxnType(e.target.value)}>
            {["deposit", "withdrawal", "dividend", "fee", "buy", "sell"].map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
          <input value={occurredAt} onChange={(e) => setOccurredAt(e.target.value)} size={22} />
          <input value={currency} onChange={(e) => setCurrency(e.target.value.toUpperCase())} size={4} />
          {txnType === "buy" || txnType === "sell" ? (
            <>
              <input placeholder="symbol" value={symbol} onChange={(e) => setSymbol(e.target.value)} size={8} />
              <input placeholder="quantity" value={quantity} onChange={(e) => setQuantity(e.target.value)} size={8} />
              <input placeholder="unit price" value={unitPrice} onChange={(e) => setUnitPrice(e.target.value)} size={8} />
            </>
          ) : (
            <input placeholder="cash amount" value={cashAmount} onChange={(e) => setCashAmount(e.target.value)} size={10} />
          )}
          <button onClick={addTransaction}>Add</button>

          {positions && (
            <>
              <h3>Positions</h3>
              <table>
                <thead><tr><th>symbol</th><th>quantity</th><th>cost basis</th><th>realized P&L</th></tr></thead>
                <tbody>
                  {positions.positions.map((p: any) => (
                    <tr key={p.instrument_id}>
                      <td>{p.symbol}</td>
                      <td>{p.quantity}</td>
                      <td>{p.cost_basis}</td>
                      <td>{p.realized_pnl}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p>Cash: {Object.entries(positions.cash).map(([c, v]) => `${v} ${c}`).join(", ")}</p>

              {positions.positions.length > 0 && (
                <>
                  <h3>Value as of</h3>
                  <input value={asOf} onChange={(e) => setAsOf(e.target.value)} size={22} />
                  <input placeholder="price" value={priceValue} onChange={(e) => setPriceValue(e.target.value)} size={8} />
                  <button onClick={addPriceAndValue}>Add price &amp; value</button>
                </>
              )}

              {valuation && (
                <table>
                  <thead><tr><th>instrument</th><th>status</th><th>market value</th><th>unrealized P&L</th></tr></thead>
                  <tbody>
                    {valuation.items.map((i: any) => (
                      <tr key={i.id}>
                        <td>{i.instrument_id}</td>
                        <td>{i.status}</td>
                        <td>{i.market_value ?? "–"}</td>
                        <td>{i.unrealized_pnl ?? "–"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </>
          )}
        </>
      )}
    </section>
  );
}
