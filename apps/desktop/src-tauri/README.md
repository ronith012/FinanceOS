# Tauri host

Real Tauri 2 project (scaffolded via `npx tauri init`, then hand-wired). On
startup (`src/lib.rs::spawn_sidecar`) it spawns
`services/api/.venv/bin/python -m financeos.main` as a child process, reads
its `{"port":...,"token":...}` stdout handshake line, and exposes it to the
frontend via the `get_connection` command (polled once) and a `sidecar-ready`
event (emitted the moment the handshake line arrives) — see
`apps/desktop/src/lib/tauri/sidecar.ts`. The child is killed when the main
window is destroyed.

CSP is restrictive (`tauri.conf.json`'s `app.security.csp`): no remote
scripts, `connect-src` limited to `'self'` and loopback, matching
`../../../06-security-testing.md`. `capabilities/default.json` only grants
`core:default` — the webview has no filesystem/shell/etc. access; it only
talks to the sidecar over `fetch()`, which needs no Tauri capability.

This assumes a `services/api/.venv` virtualenv already exists with
`financeos` installed (`pip install -e services/api`). It is not yet
bundled as a Tauri "sidecar" binary for packaging/distribution — that's
FOS-030+ (deliberately deferred, see `../../../07-backlog-roadmap.md`).
