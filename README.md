# FinanceOS

A local-first personal finance and portfolio-tracking desktop app. Import
transactions and prices from CSV/JSON, track a multi-currency portfolio
ledger with full provenance, run deterministic financial metrics, view
Recharts visualizations, and ask an AI assistant questions about your own
data — all backed by a local FastAPI service and SQLite, no data leaving
your machine.

See [`docs/backlog-status.md`](docs/backlog-status.md) for exactly which
features are done vs. partial, and
[`docs/known-limitations.md`](docs/known-limitations.md) for the honest
gaps (the AI assistant currently runs against a deterministic fake
provider, not a real LLM — see FOS-032).

## Architecture

```text
apps/desktop/              # React + TypeScript UI, packaged as a Tauri 2 desktop app
apps/desktop/src-tauri/    # Rust Tauri host — spawns the FastAPI sidecar on launch
services/api/financeos/    # FastAPI service: domain rules, persistence, API
services/api/migrations/   # Alembic migrations
fixtures/synthetic/        # Synthetic, documented known-answer fixtures
tests/{unit,integration}/  # pytest suite
docs/                       # backlog-status.md, known-limitations.md
```

The Tauri host spawns the FastAPI backend as a child process, reads a
`{"port":..., "token":...}` handshake off its stdout, and hands that to the
React frontend — so the UI only ever talks to `127.0.0.1` over that
ephemeral, randomly-generated token. Nothing is sent to any external server.

## Prerequisites

- Python 3.11+
- Node.js 18+
- Rust + Cargo (only needed to run/build the actual Tauri desktop app —
  skip this if you just want to run the backend + web UI in dev mode)
- [`uv`](https://docs.astral.sh/uv/) (or substitute plain `venv` + `pip`)

## Quick start (backend + web UI, no Rust required)

```bash
# 1. Backend
cd services/api
uv venv .venv --python 3.11
source .venv/bin/activate
uv pip install -e ".[dev]"
python -m financeos.main   # prints {"port": ..., "token": ...} and starts serving
```

```bash
# 2. Frontend (in a second terminal)
cd apps/desktop
npm install
npm run dev                 # serves at http://localhost:1420
```

Open `http://localhost:1420`, then enter the port/token printed by step 1
into the UI's "Local service connection (dev mode)" form — this stands in
for the automatic Tauri sidecar handshake described below.

## Running as a real desktop app (Tauri)

With Rust/Cargo installed, from `apps/desktop`:

```bash
npm install
npm run tauri dev
```

This builds and launches the native Tauri window, which spawns the FastAPI
sidecar itself (no manual port/token entry needed) and tears it down when
the window closes.

## Database migrations

```bash
cd services/api
source .venv/bin/activate
alembic upgrade head
```

The FastAPI app also calls `metadata.create_all()` on startup for
developer convenience; `alembic upgrade head` is the source of truth for
schema evolution going forward.

## Running the tests

```bash
source services/api/.venv/bin/activate
python -m pytest            # from the repo root; see pytest.ini
```

## Tech stack

- **Backend:** FastAPI, SQLAlchemy 2, Alembic, SQLite, Pydantic, pandas
- **Frontend:** React 18, TypeScript, Vite, Recharts
- **Desktop shell:** Tauri 2 (Rust)
