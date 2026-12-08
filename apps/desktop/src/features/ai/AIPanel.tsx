import { useEffect, useState } from "react";
import { api, ApiConfig, ApiError } from "../../lib/api/client";

interface QaEntry {
  question: string;
  answer: any;
}

/** AI is off until a provider is explicitly chosen and the user has seen
 * and approved exactly what will be sent (preview -> consent -> ask); see
 * 06-security-testing.md and 04-api-contracts.md #6. Nothing is sent to a
 * provider from this panel before that consent step. */
export function AIPanel({ config, workspaceId }: { config: ApiConfig; workspaceId: string }) {
  const [datasets, setDatasets] = useState<any[]>([]);
  const [selectedDatasetIds, setSelectedDatasetIds] = useState<string[]>([]);
  const [providers, setProviders] = useState<any[]>([]);
  const [providerId, setProviderId] = useState("");
  const [question, setQuestion] = useState("");
  const [saveEnabled, setSaveEnabled] = useState(true);
  const [preview, setPreview] = useState<any | null>(null);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [history, setHistory] = useState<QaEntry[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.listDatasets(config, workspaceId).then((r) => setDatasets(r.items)).catch(() => {});
    api.listAiProviders(config).then((r) => {
      setProviders(r.items);
      if (r.items.length && !providerId) setProviderId(r.items[0].provider_id);
    }).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspaceId, config.baseUrl, config.token]);

  function toggleDataset(id: string) {
    setPreview(null);
    setSelectedDatasetIds((prev) => (prev.includes(id) ? prev.filter((d) => d !== id) : [...prev, id]));
  }

  async function doPreview() {
    setError(null);
    if (!providerId || selectedDatasetIds.length === 0 || !question.trim()) {
      setError("Pick a provider, at least one dataset, and enter a question first.");
      return;
    }
    try {
      setBusy(true);
      const p = await api.previewAiContext(config, workspaceId, question, selectedDatasetIds, providerId);
      setPreview(p);
    } catch (e) {
      setError(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function consentAndAsk() {
    if (!preview) return;
    setError(null);
    try {
      setBusy(true);
      const consent = await api.createAiConsent(
        config,
        workspaceId,
        preview.provider_id,
        preview.context_hash,
        preview.data_scope
      );
      const answer = await api.askAi(config, workspaceId, {
        consentId: consent.consent_id,
        question,
        datasetIds: selectedDatasetIds,
        providerId: preview.provider_id,
        saveEnabled,
        conversationId,
      });
      if (answer.conversation_id) setConversationId(answer.conversation_id);
      setHistory((prev) => [...prev, { question, answer }]);
      setPreview(null);
      setQuestion("");
    } catch (e) {
      setError(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function clearHistory() {
    setError(null);
    try {
      if (conversationId) await api.clearAiConversation(config, conversationId);
    } catch (e) {
      setError(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
      return;
    }
    setConversationId(null);
    setHistory([]);
  }

  return (
    <section>
      <h2>AI assistant</h2>
      <p className="hint">
        Optional and off by default. Nothing below is sent to a provider until you review the exact
        context and explicitly grant consent.
      </p>
      {error && <p className="error">{error}</p>}

      <label>
        provider{" "}
        <select value={providerId} onChange={(e) => { setProviderId(e.target.value); setPreview(null); }}>
          {providers.map((p) => (
            <option key={p.provider_id} value={p.provider_id}>
              {p.provider_id} ({p.model_id})
            </option>
          ))}
        </select>
      </label>

      <fieldset>
        <legend>datasets in scope</legend>
        {datasets.map((d) => (
          <label key={d.id} style={{ display: "block" }}>
            <input
              type="checkbox"
              checked={selectedDatasetIds.includes(d.id)}
              onChange={() => toggleDataset(d.id)}
            />
            {d.name}
          </label>
        ))}
      </fieldset>

      <label style={{ display: "block" }}>
        question{" "}
        <input
          type="text"
          value={question}
          onChange={(e) => { setQuestion(e.target.value); setPreview(null); }}
          placeholder="What was the revenue?"
          style={{ width: "100%" }}
        />
      </label>

      <label>
        <input type="checkbox" checked={saveEnabled} onChange={(e) => setSaveEnabled(e.target.checked)} />
        save this exchange to local history
      </label>

      <button onClick={doPreview} disabled={busy}>Preview what will be sent</button>

      {preview && (
        <div className="ai-preview">
          <h3>Review before consenting</h3>
          <dl>
            <dt>provider</dt>
            <dd>{preview.provider_id} ({preview.model_id})</dd>
            <dt>context hash</dt>
            <dd><code>{preview.context_hash}</code></dd>
            <dt>estimated tokens</dt>
            <dd>{preview.estimated_tokens}</dd>
          </dl>
          <pre className="ai-redacted-preview">{preview.redacted_preview}</pre>
          <button onClick={consentAndAsk} disabled={busy}>I consent — send this and ask</button>
        </div>
      )}

      <h3>History {history.length > 0 && <button onClick={clearHistory}>Clear history</button>}</h3>
      {history.length === 0 && <p>No questions asked yet.</p>}
      {history.map((entry, idx) => (
        <article key={idx} className="ai-answer">
          <p><strong>Q:</strong> {entry.question}</p>
          <p>
            <strong>status:</strong> {entry.answer.status} ·{" "}
            <strong>provider:</strong> {entry.answer.provider?.provider_id}
          </p>
          <p>{entry.answer.answer || <em>(no answer produced)</em>}</p>
          {entry.answer.claims?.map((claim: any, cIdx: number) => (
            <div key={cIdx} className="ai-claim">
              <p>{claim.text}</p>
              {claim.unsupported ? (
                <p className="ai-unsupported">unsupported — no valid citation</p>
              ) : (
                <ul>
                  {claim.citation_ids.map((cid: string) => {
                    const citation = entry.answer.citations?.find((c: any) => c.citation_id === cid);
                    return (
                      <li key={cid}>
                        {citation
                          ? `${citation.field_name}: ${citation.excerpt} (${citation.source_record_locator})`
                          : cid}
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          ))}
          {entry.answer.limitations?.length > 0 && (
            <ul className="ai-limitations">
              {entry.answer.limitations.map((l: string, lIdx: number) => <li key={lIdx}>{l}</li>)}
            </ul>
          )}
        </article>
      ))}
    </section>
  );
}
