import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev-mode notes (see docs/known-limitations.md): this serves the UI via
// Vite's dev server rather than the Tauri shell, because no Rust/cargo
// toolchain was available to build apps/desktop/src-tauri in this
// environment. The CSP, loopback-only binding, and ephemeral session token
// rules in 06-security-testing.md still apply to the FastAPI service; the
// Tauri packaging step (FOS-003/004/038) remains a follow-up.
export default defineConfig({
  plugins: [react()],
  server: { port: 1420, strictPort: true },
});
