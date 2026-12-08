/**
 * Typed API client (02-architecture.md #2). In the packaged Tauri app the
 * base URL/token come from the sidecar handshake; in this dev-mode build
 * (no Tauri/cargo toolchain available to build the shell) they are entered
 * once and held only in sessionStorage, never written to disk.
 */
export interface ApiConfig {
  baseUrl: string;
  token: string;
}

export class ApiError extends Error {
  code: string;
  details: unknown;
  constructor(code: string, message: string, details: unknown) {
    super(message);
    this.code = code;
    this.details = details;
  }
}

function requestId(): string {
  return crypto.randomUUID();
}

export async function apiFetch<T>(
  config: ApiConfig,
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${config.token}`);
  headers.set("X-Request-Id", requestId());
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const resp = await fetch(`${config.baseUrl}${path}`, { ...init, headers });
  if (resp.status === 204) return undefined as T;
  const body = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const err = body?.error ?? { code: "INTERNAL_ERROR", message: resp.statusText, details: {} };
    throw new ApiError(err.code, err.message, err.details);
  }
  return body as T;
}

export const api = {
  capabilities: (c: ApiConfig) => apiFetch(c, "/api/v1/capabilities"),
  listWorkspaces: (c: ApiConfig) => apiFetch<{ items: any[] }>(c, "/api/v1/workspaces"),
  createWorkspace: (c: ApiConfig, name: string, synthetic = false) =>
    apiFetch<any>(c, "/api/v1/workspaces", { method: "POST", body: JSON.stringify({ name, synthetic }) }),

  previewImport: (c: ApiConfig, wid: string, file: File, fileFormat: string) => {
    const form = new FormData();
    form.append("file", file);
    return apiFetch<any>(
      c,
      `/api/v1/workspaces/${wid}/imports/preview?file_format=${fileFormat}`,
      { method: "POST", body: form },
    );
  },
  validateImport: (c: ApiConfig, wid: string, iid: string, datasetName: string, fields: any[]) =>
    apiFetch<any>(c, `/api/v1/workspaces/${wid}/imports/${iid}/validate`, {
      method: "POST",
      body: JSON.stringify({ dataset_name: datasetName, fields }),
    }),
  commitImport: (c: ApiConfig, wid: string, iid: string, acceptMode: string) =>
    apiFetch<any>(c, `/api/v1/workspaces/${wid}/imports/${iid}/commit`, {
      method: "POST",
      body: JSON.stringify({ accept_mode: acceptMode }),
    }),

  listDatasets: (c: ApiConfig, wid: string) => apiFetch<{ items: any[] }>(c, `/api/v1/workspaces/${wid}/datasets`),
  getDataset: (c: ApiConfig, did: string) => apiFetch<any>(c, `/api/v1/datasets/${did}`),
  getRecords: (c: ApiConfig, did: string) => apiFetch<{ items: any[] }>(c, `/api/v1/datasets/${did}/records`),
  getProvenance: (c: ApiConfig, rid: string) => apiFetch<any>(c, `/api/v1/records/${rid}/provenance`),

  runAnalysis: (
    c: ApiConfig,
    wid: string,
    params: {
      metricId: string;
      groupByFieldIds?: string[];
      valueFieldId?: string;
      periodFieldId?: string;
      numeratorFieldId?: string;
      denominatorFieldId?: string;
    }
  ) =>
    apiFetch<any>(c, `/api/v1/workspaces/${wid}/analysis-runs`, {
      method: "POST",
      body: JSON.stringify({
        metric_id: params.metricId,
        group_by_field_ids: params.groupByFieldIds ?? [],
        value_field_id: params.valueFieldId,
        period_field_id: params.periodFieldId,
        numerator_field_id: params.numeratorFieldId,
        denominator_field_id: params.denominatorFieldId,
      }),
    }),

  listPortfolios: (c: ApiConfig, wid: string) => apiFetch<{ items: any[] }>(c, `/api/v1/workspaces/${wid}/portfolios`),
  createPortfolio: (c: ApiConfig, wid: string, name: string, baseCurrency: string) =>
    apiFetch<any>(c, `/api/v1/workspaces/${wid}/portfolios`, {
      method: "POST",
      body: JSON.stringify({ name, base_currency: baseCurrency }),
    }),
  addTransaction: (c: ApiConfig, pid: string, payload: any) =>
    apiFetch<any>(c, `/api/v1/portfolios/${pid}/transactions`, { method: "POST", body: JSON.stringify(payload) }),
  getPositions: (c: ApiConfig, pid: string) => apiFetch<any>(c, `/api/v1/portfolios/${pid}/positions`),
  addPrice: (c: ApiConfig, instrumentId: string, payload: any) =>
    apiFetch<any>(c, `/api/v1/portfolio-instruments/${instrumentId}/prices`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  createValuation: (c: ApiConfig, pid: string, asOf: string) =>
    apiFetch<any>(c, `/api/v1/portfolios/${pid}/valuations`, { method: "POST", body: JSON.stringify({ as_of: asOf }) }),
  getValuation: (c: ApiConfig, vid: string) => apiFetch<any>(c, `/api/v1/portfolio-valuations/${vid}`),
  listValuations: (c: ApiConfig, pid: string) => apiFetch<{ items: any[] }>(c, `/api/v1/portfolios/${pid}/valuations`),
  importTransactions: (
    c: ApiConfig,
    pid: string,
    datasetId: string,
    fieldMapping: Record<string, string | null>,
    acceptMode: string
  ) =>
    apiFetch<any>(c, `/api/v1/portfolios/${pid}/transactions/import`, {
      method: "POST",
      body: JSON.stringify({ dataset_id: datasetId, field_mapping: fieldMapping, accept_mode: acceptMode }),
    }),
  importPrices: (
    c: ApiConfig,
    pid: string,
    datasetId: string,
    fieldMapping: Record<string, string | null>,
    acceptMode: string
  ) =>
    apiFetch<any>(c, `/api/v1/portfolios/${pid}/prices/import`, {
      method: "POST",
      body: JSON.stringify({ dataset_id: datasetId, field_mapping: fieldMapping, accept_mode: acceptMode }),
    }),

  listAiProviders: (c: ApiConfig) => apiFetch<{ items: any[] }>(c, "/api/v1/ai/providers"),
  previewAiContext: (c: ApiConfig, workspaceId: string, question: string, datasetIds: string[], providerId: string) =>
    apiFetch<any>(c, "/api/v1/ai/context-preview", {
      method: "POST",
      body: JSON.stringify({ workspace_id: workspaceId, question, dataset_ids: datasetIds, provider_id: providerId }),
    }),
  createAiConsent: (c: ApiConfig, workspaceId: string, providerId: string, contextHash: string, dataScope: any) =>
    apiFetch<any>(c, "/api/v1/ai/consents", {
      method: "POST",
      body: JSON.stringify({
        workspace_id: workspaceId,
        provider_id: providerId,
        context_hash: contextHash,
        data_scope: dataScope,
      }),
    }),
  askAi: (
    c: ApiConfig,
    wid: string,
    params: {
      consentId: string;
      question: string;
      datasetIds: string[];
      providerId: string;
      saveEnabled: boolean;
      conversationId?: string | null;
    }
  ) =>
    apiFetch<any>(c, `/api/v1/workspaces/${wid}/ai/answers`, {
      method: "POST",
      body: JSON.stringify({
        consent_id: params.consentId,
        question: params.question,
        dataset_ids: params.datasetIds,
        provider_id: params.providerId,
        save_enabled: params.saveEnabled,
        conversation_id: params.conversationId ?? null,
      }),
    }),
  clearAiConversation: (c: ApiConfig, conversationId: string) =>
    apiFetch<void>(c, `/api/v1/ai/conversations/${conversationId}`, { method: "DELETE" }),
};
