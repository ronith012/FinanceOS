import { Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";

interface ValuationItem {
  instrument_id: string;
  market_value: string | null;
  currency_code: string;
  status: string;
}

const PALETTE = ["#2563eb", "#16a34a", "#d97706", "#dc2626", "#7c3aed", "#0891b2", "#be185d"];

/** Allocation by market value, keyed by instrument symbol (falls back to the
 * raw instrument id if a symbol lookup isn't available) plus a cash slice. */
export function AllocationChart({
  items,
  symbolsByInstrumentId,
  cash,
}: {
  items: ValuationItem[];
  symbolsByInstrumentId: Record<string, string>;
  cash: Record<string, string>;
}) {
  const slices = items
    .filter((i) => i.market_value !== null)
    .map((i) => ({
      name: symbolsByInstrumentId[i.instrument_id] ?? i.instrument_id,
      value: Math.abs(Number(i.market_value)),
      currency: i.currency_code,
    }));

  for (const [currency, amount] of Object.entries(cash)) {
    const value = Math.abs(Number(amount));
    if (value > 0) slices.push({ name: `Cash (${currency})`, value, currency });
  }

  if (slices.length === 0) {
    return <p className="chart-empty">No valued positions or cash to show allocation for.</p>;
  }

  return (
    <div className="allocation-chart">
      <ResponsiveContainer width="100%" height={280}>
        <PieChart>
          <Pie data={slices} dataKey="value" nameKey="name" cx="50%" cy="50%" outerRadius={100} label>
            {slices.map((_, idx) => (
              <Cell key={idx} fill={PALETTE[idx % PALETTE.length]} />
            ))}
          </Pie>
          <Tooltip formatter={(value: unknown, _name, props: any) => [`${value} ${props.payload.currency}`, props.payload.name]} />
          <Legend />
        </PieChart>
      </ResponsiveContainer>
    </div>
  );
}
