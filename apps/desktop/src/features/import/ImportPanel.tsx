import { useState } from "react";
import { api, ApiConfig, ApiError } from "../../lib/api/client";

const SEMANTIC_TYPES = [
  "text", "integer", "decimal", "date", "datetime", "boolean",
  "currency_amount", "percentage", "quantity",
];

type FieldDraft = {
  source_name: string;
  display_name: string;
  semantic_type: string;
  currency_code: string;
  unit_code: string;
};

export function ImportPanel({ config, workspaceId }: { config: ApiConfig; workspaceId: string }) {
  const [preview, setPreview] = useState<any | null>(null);
  const [fields, setFields] = useState<FieldDraft[]>([]);
  const [datasetName, setDatasetName] = useState("");
  const [report, setReport] = useState<any | null>(null);
  const [acceptMode, setAcceptMode] = useState("all_valid");
  const [result, setResult] = useState<any | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleFile(file: File) {
    setError(null);
    setResult(null);
    try {
      const ext = file.name.split(".").pop()?.toLowerCase();
      const format = ext === "jsonl" ? "jsonl" : ext === "json" ? "json" : "csv";
      const p = await api.previewImport(config, workspaceId, file, format);
      setPreview(p);
      setDatasetName(file.name.replace(/\.[^.]+$/, ""));
      setFields(
        p.columns.map((c: string) => ({
          source_name: c,
          display_name: c,
          semantic_type: "text",
          currency_code: "",
          unit_code: "",
        })),
      );
      setReport(null);
    } catch (e) {
      setError(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    }
  }

  async function validate() {
    try {
      const payload = fields.map((f) => ({
        source_name: f.source_name,
        display_name: f.display_name,
        semantic_type: f.semantic_type,
        currency_code: f.currency_code || null,
        unit_code: f.unit_code || null,
      }));
      const r = await api.validateImport(config, workspaceId, preview.import_id, datasetName, payload);
      setReport(r);
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    }
  }

  async function commit() {
    try {
      const r = await api.commitImport(config, workspaceId, preview.import_id, acceptMode);
      setResult(r);
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    }
  }

  return (
    <section>
      <h2>Import CSV / JSON / JSONL</h2>
      {error && <p className="error">{error}</p>}
      <input
        type="file"
        accept=".csv,.json,.jsonl"
        onChange={(e) => e.target.files?.[0] && handleFile(e.target.files[0])}
      />

      {preview && (
        <>
          <p>
            {preview.source_file.original_name} — {preview.source_file.byte_size} bytes —{" "}
            {preview.estimated_record_count} records (sha256 {preview.source_file.sha256.slice(0, 12)}…)
          </p>
          <label>
            Dataset name <input value={datasetName} onChange={(e) => setDatasetName(e.target.value)} />
          </label>
          <table>
            <thead>
              <tr>
                <th>Source column</th>
                <th>Semantic type</th>
                <th>Currency code</th>
                <th>Unit code</th>
              </tr>
            </thead>
            <tbody>
              {fields.map((f, idx) => (
                <tr key={f.source_name}>
                  <td>{f.source_name}</td>
                  <td>
                    <select
                      value={f.semantic_type}
                      onChange={(e) => {
                        const next = [...fields];
                        next[idx] = { ...f, semantic_type: e.target.value };
                        setFields(next);
                      }}
                    >
                      {SEMANTIC_TYPES.map((t) => (
                        <option key={t}>{t}</option>
                      ))}
                    </select>
                  </td>
                  <td>
                    <input
                      size={5}
                      value={f.currency_code}
                      onChange={(e) => {
                        const next = [...fields];
                        next[idx] = { ...f, currency_code: e.target.value.toUpperCase() };
                        setFields(next);
                      }}
                    />
                  </td>
                  <td>
                    <input
                      size={8}
                      value={f.unit_code}
                      onChange={(e) => {
                        const next = [...fields];
                        next[idx] = { ...f, unit_code: e.target.value };
                        setFields(next);
                      }}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <button onClick={validate}>Validate</button>

          {report && (
            <div>
              <p>
                total {report.total} · valid {report.valid} · invalid {report.invalid} · warnings {report.warnings}
              </p>
              <ul>
                {report.issues.slice(0, 20).map((i: any, idx: number) => (
                  <li key={idx} className={i.severity === "error" ? "error" : "warn"}>
                    [{i.code}] row {i.source_record_number ?? "-"} field "{i.field_name ?? "-"}": {i.message}
                  </li>
                ))}
              </ul>
              <label>
                Accept mode{" "}
                <select value={acceptMode} onChange={(e) => setAcceptMode(e.target.value)}>
                  <option value="all_valid">all_valid (keep valid rows, report rejects)</option>
                  <option value="all_or_nothing">all_or_nothing (atomic)</option>
                </select>
              </label>{" "}
              <button onClick={commit}>Commit import</button>
            </div>
          )}

          {result && (
            <p>
              Committed dataset <code>{result.dataset_id}</code> — status {result.status}, {result.row_count} rows.
            </p>
          )}
        </>
      )}
    </section>
  );
}
