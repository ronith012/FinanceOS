# Tauri host — not built in this environment

This directory holds only a placeholder `tauri.conf.json` documenting the
intended security configuration (restrictive CSP, no remote scripts,
loopback-only `connect-src`, narrow capabilities — see
`../../../06-security-testing.md`). There is no `src/` (Rust) code and no
`Cargo.toml` here because this build environment has no `cargo`/`rustc`
installed, so nothing here could be compiled or verified.

To pick this up: install the Rust toolchain, run `cargo tauri init` from
`apps/desktop/`, point its `beforeDevCommand`/`beforeBuildCommand` at the
existing `npm run dev`/`npm run build` scripts, wire its sidecar
configuration to `services/api/financeos/main.py` (which already prints
the `{"port":...,"token":...}` handshake line this host should read), and
replace the dev-mode `ConnectionSettings` form in
`apps/desktop/src/features/workspace/ConnectionSettings.tsx` with the
real handshake. See `../../../docs/known-limitations.md`.
