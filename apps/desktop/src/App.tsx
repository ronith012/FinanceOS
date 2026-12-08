import { useEffect, useState } from "react";
import { ApiConfig } from "./lib/api/client";
import { isTauri, getSidecarConnection } from "./lib/tauri/sidecar";
import { ConnectionSettings } from "./features/workspace/ConnectionSettings";
import { WorkspacePanel } from "./features/workspace/WorkspacePanel";
import { ImportPanel } from "./features/import/ImportPanel";
import { DatasetPanel } from "./features/data/DatasetPanel";
import { PortfolioPanel } from "./features/portfolio/PortfolioPanel";
import { AIPanel } from "./features/ai/AIPanel";

type Tab = "import" | "data" | "portfolio" | "ai";

function loadDevConfig(): ApiConfig {
  return {
    baseUrl: sessionStorage.getItem("financeos.baseUrl") ?? "http://127.0.0.1:8000",
    token: sessionStorage.getItem("financeos.token") ?? "",
  };
}

export default function App() {
  const [config, setConfig] = useState<ApiConfig | null>(isTauri() ? null : loadDevConfig());
  const [workspaceId, setWorkspaceId] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("import");

  useEffect(() => {
    if (isTauri()) {
      getSidecarConnection().then(setConfig);
    }
  }, []);

  function updateConfig(next: ApiConfig) {
    sessionStorage.setItem("financeos.baseUrl", next.baseUrl);
    sessionStorage.setItem("financeos.token", next.token);
    setConfig(next);
  }

  if (!config) {
    return (
      <div className="app">
        <h1>FinanceOS</h1>
        <p>Starting local service…</p>
      </div>
    );
  }

  return (
    <div className="app">
      <h1>FinanceOS</h1>
      <p>Local-first financial research terminal — synthetic data only in this build.</p>
      {!isTauri() && <ConnectionSettings config={config} onChange={updateConfig} />}
      <WorkspacePanel config={config} selected={workspaceId} onSelect={setWorkspaceId} />

      {workspaceId && (
        <>
          <nav>
            <button aria-current={tab === "import"} onClick={() => setTab("import")}>Import</button>
            <button aria-current={tab === "data"} onClick={() => setTab("data")}>Data &amp; Analysis</button>
            <button aria-current={tab === "portfolio"} onClick={() => setTab("portfolio")}>Portfolio</button>
            <button aria-current={tab === "ai"} onClick={() => setTab("ai")}>AI</button>
          </nav>
          {tab === "import" && <ImportPanel config={config} workspaceId={workspaceId} />}
          {tab === "data" && <DatasetPanel config={config} workspaceId={workspaceId} />}
          {tab === "portfolio" && <PortfolioPanel config={config} workspaceId={workspaceId} />}
          {tab === "ai" && <AIPanel config={config} workspaceId={workspaceId} />}
        </>
      )}
    </div>
  );
}
