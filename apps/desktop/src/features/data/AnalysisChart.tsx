import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

interface AnalysisResultRow {
  dimension_key: string;
  value: string | null;
  unit_code: string | null;
  currency_code: string | null;
  issue_code: string | null;
}

/** Shortens a dimension_key like "Q1|period=2024-02" down to its last
 * component, since the group/period/record prefix is usually redundant
 * with the chart's title once results are already scoped to one run. */
function shortLabel(dimensionKey: string): string {
  const parts = dimensionKey.split("|");
  return parts[parts.length - 1] || dimensionKey;
}

export function AnalysisChart({ results }: { results: AnalysisResultRow[] }) {
  const plottable = results
    .filter((r) => r.value !== null)
    .map((r) => ({
      label: shortLabel(r.dimension_key),
      value: Number(r.value),
      unit: r.currency_code ?? r.unit_code ?? "",
    }));
  const omitted = results.length - plottable.length;

  if (plottable.length === 0) {
    return <p className="chart-empty">No plottable (non-null) results to chart.</p>;
  }

  const unit = plottable[0]?.unit;

  return (
    <div className="analysis-chart">
      <ResponsiveContainer width="100%" height={280}>
        <BarChart data={plottable} margin={{ top: 8, right: 16, left: 8, bottom: 8 }}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis dataKey="label" />
          <YAxis />
          <Tooltip
            formatter={(value: unknown) => [
              unit ? `${value} ${unit}` : String(value),
              "value",
            ]}
          />
          <Bar dataKey="value" fill="#2563eb" />
        </BarChart>
      </ResponsiveContainer>
      {omitted > 0 && (
        <p className="chart-note">
          {omitted} result{omitted === 1 ? "" : "s"} omitted from the chart (null value / issue).
        </p>
      )}
    </div>
  );
}
