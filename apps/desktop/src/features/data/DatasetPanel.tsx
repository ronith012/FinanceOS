import { useEffect, useState } from "react";
import { api, ApiConfig, ApiError } from "../../lib/api/client";
import { AnalysisChart } from "./AnalysisChart";

export function DatasetPanel({ config, workspaceId }: { config: ApiConfig; workspaceId: string }) {
  const [datasets, setDatasets] = useState<any[]>([]);
  const [selected, setSelected] = useState<any | null>(null);
  const [records, setRecords] = useState<any[]>([]);
  const [provenance, setProvenance] = useState<any | null>(null);
  const [metricId, setMetricId] = useState("sum");
  const [valueFieldId, setValueFieldId] = useState("");
  const [periodFieldId, setPeriodFieldId] = useState("");
  const [numeratorFieldId, setNumeratorFieldId] = useState("");
  const [denominatorFieldId, setDenominatorFieldId] = useState("");
  const [groupByFieldId, setGroupByFieldId] = useState("");
  const [analysisResult, setAnalysisResult] = useState<any | null>(null);
  const [error, setError] = useState<string | null>(null);

  const AGGREGATE_METRICS = ["count", "sum", "mean", "min", "max"];
  const PERIOD_METRICS = ["change_absolute", "change_percent"];
  const RATIO_METRICS = ["margin_percent", "ratio"];

  useEffect(() => {
    api.listDatasets(config, workspaceId).then((r) => setDatasets(r.items)).catch(() => {});
  }, [workspaceId, config.baseUrl, config.token]);

  async function open(datasetSummary: any) {
    try {
      const detail = await api.getDataset(config, datasetSummary.id);
      setSelected(detail);
      const rec = await api.getRecords(config, datasetSummary.id);
      setRecords(rec.items);
      setProvenance(null);
      setAnalysisResult(null);
      if (detail.fields.length) {
        setValueFieldId(detail.fields[0].id);
        setNumeratorFieldId(detail.fields[0].id);
        setDenominatorFieldId(detail.fields[0].id);
        setPeriodFieldId(detail.fields[0].id);
      }
      setGroupByFieldId("");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function showProvenance(recordId: string) {
    try {
      setProvenance(await api.getProvenance(config, recordId));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function runMetric() {
    try {
      const groupByFieldIds = groupByFieldId ? [groupByFieldId] : [];
      const r = PERIOD_METRICS.includes(metricId)
        ? await api.runAnalysis(config, workspaceId, {
            metricId,
            groupByFieldIds,
            valueFieldId,
            periodFieldId,
          })
        : RATIO_METRICS.includes(metricId)
        ? await api.runAnalysis(config, workspaceId, {
            metricId,
            groupByFieldIds,
            numeratorFieldId,
            denominatorFieldId,
          })
        : await api.runAnalysis(config, workspaceId, { metricId, groupByFieldIds, valueFieldId });
      setAnalysisResult(r);
    } catch (e) {
      setError(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    }
  }

  return (
    <section>
      <h2>Datasets</h2>
      {error && <p className="error">{error}</p>}
      <ul>
        {datasets.map((d) => (
          <li key={d.id}>
            <button onClick={() => open(d)}>
              {d.name} ({d.status}, {d.row_count} rows)
            </button>
          </li>
        ))}
      </ul>

      {selected && (
        <>
          <h3>{selected.name}</h3>
          <table>
            <thead>
              <tr>
                {selected.fields.map((f: any) => (
                  <th key={f.id}>{f.display_name}</th>
                ))}
                <th>provenance</th>
              </tr>
            </thead>
            <tbody>
              {records.map((r) => (
                <tr key={r.record_id}>
                  {selected.fields.map((f: any) => (
                    <td key={f.id}>
                      {r.values[f.display_name]?.status === "valid"
                        ? r.values[f.display_name]?.value
                        : <em>{r.values[f.display_name]?.status ?? "–"}</em>}
                    </td>
                  ))}
                  <td>
                    <button onClick={() => showProvenance(r.record_id)}>trace</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          {provenance && (
            <pre>{JSON.stringify(provenance, null, 2)}</pre>
          )}

          <h3>Run a metric</h3>
          <select value={metricId} onChange={(e) => setMetricId(e.target.value)}>
            {[...AGGREGATE_METRICS, ...PERIOD_METRICS, ...RATIO_METRICS].map((m) => (
              <option key={m}>{m}</option>
            ))}
          </select>

          {PERIOD_METRICS.includes(metricId) ? (
            <>
              <label>
                value field{" "}
                <select value={valueFieldId} onChange={(e) => setValueFieldId(e.target.value)}>
                  {selected.fields.map((f: any) => (
                    <option key={f.id} value={f.id}>
                      {f.display_name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                period field{" "}
                <select value={periodFieldId} onChange={(e) => setPeriodFieldId(e.target.value)}>
                  {selected.fields.map((f: any) => (
                    <option key={f.id} value={f.id}>
                      {f.display_name}
                    </option>
                  ))}
                </select>
              </label>
            </>
          ) : RATIO_METRICS.includes(metricId) ? (
            <>
              <label>
                numerator field{" "}
                <select value={numeratorFieldId} onChange={(e) => setNumeratorFieldId(e.target.value)}>
                  {selected.fields.map((f: any) => (
                    <option key={f.id} value={f.id}>
                      {f.display_name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                denominator field{" "}
                <select value={denominatorFieldId} onChange={(e) => setDenominatorFieldId(e.target.value)}>
                  {selected.fields.map((f: any) => (
                    <option key={f.id} value={f.id}>
                      {f.display_name}
                    </option>
                  ))}
                </select>
              </label>
            </>
          ) : (
            <select value={valueFieldId} onChange={(e) => setValueFieldId(e.target.value)}>
              {selected.fields.map((f: any) => (
                <option key={f.id} value={f.id}>
                  {f.display_name}
                </option>
              ))}
            </select>
          )}

          <label>
            group by (optional){" "}
            <select value={groupByFieldId} onChange={(e) => setGroupByFieldId(e.target.value)}>
              <option value="">(none)</option>
              {selected.fields.map((f: any) => (
                <option key={f.id} value={f.id}>
                  {f.display_name}
                </option>
              ))}
            </select>
          </label>

          <button onClick={runMetric}>Run</button>

          {analysisResult && (
            <>
              <table>
                <thead>
                  <tr><th>group</th><th>value</th><th>unit/currency</th><th>valid</th><th>missing</th></tr>
                </thead>
                <tbody>
                  {analysisResult.results.map((r: any, idx: number) => (
                    <tr key={idx}>
                      <td>{r.dimension_key}</td>
                      <td>{r.value ?? <em>null ({r.issue_code})</em>}</td>
                      <td>{r.currency_code ?? r.unit_code ?? "–"}</td>
                      <td>{r.valid_count}</td>
                      <td>{r.missing_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <AnalysisChart results={analysisResult.results} />
            </>
          )}
        </>
      )}
    </section>
  );
}
