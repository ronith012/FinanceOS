import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import type { ApiConfig } from "../api/client";

interface SidecarConnection {
  port: number;
  token: string;
}

/** True when running inside the Tauri desktop shell, false in a plain browser/dev-server tab. */
export function isTauri(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

/**
 * Resolves once the Rust host's sidecar handshake (apps/desktop/src-tauri/src/lib.rs)
 * has read the FastAPI process's `{"port":...,"token":...}` stdout line. The
 * command returns immediately if the handshake already happened before this
 * call; otherwise it falls back to the "sidecar-ready" event the host emits
 * the moment it does.
 */
export async function getSidecarConnection(): Promise<ApiConfig> {
  try {
    const conn = await invoke<SidecarConnection>("get_connection");
    return toApiConfig(conn);
  } catch {
    return new Promise((resolve) => {
      const unlistenPromise = listen<SidecarConnection>("sidecar-ready", (event) => {
        resolve(toApiConfig(event.payload));
        unlistenPromise.then((unlisten) => unlisten());
      });
    });
  }
}

function toApiConfig(conn: SidecarConnection): ApiConfig {
  return { baseUrl: `http://127.0.0.1:${conn.port}`, token: conn.token };
}
