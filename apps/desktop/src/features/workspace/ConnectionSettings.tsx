import { useState } from "react";
import type { ApiConfig } from "../../lib/api/client";

/**
 * In the Tauri shell the host performs the sidecar handshake automatically
 * (src-tauri/src/lib.rs) and this form is never rendered (see App.tsx). It's
 * only shown when running the plain Vite dev server directly in a browser
 * tab, for manual testing without the native shell. The token is kept in
 * sessionStorage only, cleared when the tab closes, never written to disk.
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
