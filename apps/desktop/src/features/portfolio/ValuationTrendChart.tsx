import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

interface ValuationRunSummary {
  valuation_run_id: string;
  as_of: string;
  status: string;
  totals: Record<string, string>;
}

/** Plots one line per currency since valuations are never FX-converted
 * (fx_policy is always "same_currency_only" — see portfolio_service.py). */
export function ValuationTrendChart({ runs }: { runs: ValuationRunSummary[] }) {
  const currencies = Array.from(new Set(runs.flatMap((r) => Object.keys(r.totals)))).sort();

  const plottable = runs
    .map((r) => {
      const point: Record<string, number | string> = { as_of: r.as_of };
      for (const c of currencies) point[c] = Number(r.totals[c] ?? 0);
      return point;
    })
    .filter(() => currencies.length > 0);

  if (plottable.length < 2) {
    return <p className="chart-empty">Add valuations at two or more dates to see a trend line.</p>;
  }

  const palette = ["#2563eb", "#16a34a", "#d97706", "#dc2626", "#7c3aed"];

  return (
    <div className="valuation-trend-chart">
      <ResponsiveContainer width="100%" height={260}>
        <LineChart data={plottable} margin={{ top: 8, right: 16, left: 8, bottom: 8 }}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis dataKey="as_of" />
          <YAxis />
          <Tooltip />
          {currencies.map((c, idx) => (
            <Line key={c} type="monotone" dataKey={c} name={c} stroke={palette[idx % palette.length]} />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
