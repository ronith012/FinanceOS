import { useState } from "react";
import type { ApiConfig } from "../../lib/api/client";

/**
 * In the packaged app the Tauri host performs the sidecar handshake and the
 * UI never asks for this. This dev-mode form exists only because no
 * Rust/cargo toolchain was available to build apps/desktop/src-tauri here
 * (see docs/known-limitations.md). The token is kept in sessionStorage
 * only, cleared when the tab closes, never written to disk.
 */
export function ConnectionSettings({
  config,
  onChange,
}: {
  config: ApiConfig;
  onChange: (c: ApiConfig) => void;
}) {
  const [draft, setDraft] = useState(config);
  return (
    <fieldset>
      <legend>Local service connection (dev mode)</legend>
      <label>
        Base URL{" "}
        <input
          value={draft.baseUrl}
          onChange={(e) => setDraft({ ...draft, baseUrl: e.target.value })}
          size={28}
        />
      </label>{" "}
      <label>
        Session token{" "}
        <input
          value={draft.token}
          onChange={(e) => setDraft({ ...draft, token: e.target.value })}
          size={28}
          type="password"
        />
      </label>{" "}
      <button onClick={() => onChange(draft)}>Connect</button>
    </fieldset>
  );
}
