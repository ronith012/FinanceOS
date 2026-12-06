import { useEffect, useState } from "react";
import { api, ApiConfig, ApiError } from "../../lib/api/client";

export function WorkspacePanel({
  config,
  selected,
  onSelect,
}: {
  config: ApiConfig;
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const [workspaces, setWorkspaces] = useState<any[]>([]);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    try {
      const res = await api.listWorkspaces(config);
      setWorkspaces(res.items);
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  useEffect(() => {
    refresh();
  }, [config.baseUrl, config.token]);

  async function create() {
    if (!name.trim()) return;
    try {
      const ws = await api.createWorkspace(config, name.trim());
      setName("");
      await refresh();
      onSelect(ws.id);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  return (
    <section>
      <h2>Workspaces</h2>
      {error && <p className="error">{error}</p>}
      <ul>
        {workspaces.map((w) => (
          <li key={w.id}>
            <button aria-current={w.id === selected} onClick={() => onSelect(w.id)}>
              {w.name} {w.synthetic ? <span className="synthetic-badge">synthetic</span> : null}
            </button>
          </li>
        ))}
      </ul>
      <input placeholder="New workspace name" value={name} onChange={(e) => setName(e.target.value)} />
      <button onClick={create}>Create workspace</button>
    </section>
  );
}
