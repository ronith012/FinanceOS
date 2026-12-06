# FinanceOS

An open-source, local-first financial information, portfolio-tracking, and
research terminal. The full product specification lives alongside this
repository at `~/Desktop/{01-prd,02-architecture,03-data-model,
04-api-contracts,05-data-rules,06-security-testing,07-backlog-roadmap}.md`
— those files are the product/technical source of truth; this README only
orients you inside the code.

See [`docs/backlog-status.md`](docs/backlog-status.md) for exactly which
backlog items this increment implements, and
[`docs/known-limitations.md`](docs/known-limitations.md) for the honest
gaps (most importantly: **no Tauri host is built**, because this
environment has no Rust/cargo toolchain — the UI runs as a plain web app
against the FastAPI service in dev mode).

## Layout

```text
services/api/financeos/   # FastAPI service: domain rules, persistence, API
services/api/migrations/  # Alembic migrations
apps/desktop/              # React/TS UI (Vite dev server; Tauri host not built, see src-tauri/README.md)
fixtures/synthetic/        # Synthetic, documented known-answer fixtures
tests/{unit,integration}/  # pytest suite (59 tests)
docs/                      # backlog-status.md, known-limitations.md
```

## Running the backend

```bash
cd services/api
uv venv .venv --python 3.11
source .venv/bin/activate
uv pip install -e ".[dev]"
python -m financeos.main   # prints {"port":...,"token":...}, serves on that port
```

## Running the tests

```bash
source services/api/.venv/bin/activate
python -m pytest           # from the repo root; see pytest.ini
```

## Running the UI (dev mode)

```bash
cd apps/desktop
npm install
npm run dev                 # http://localhost:1420
```

Start the backend first, note the printed port/token, and enter them in
the UI's "Local service connection (dev mode)" form — a stand-in for the
Tauri sidecar handshake that would normally do this automatically.

## Database migrations

```bash
cd services/api
source .venv/bin/activate
alembic upgrade head
```

The FastAPI app also calls `metadata.create_all()` on startup for
developer convenience; `alembic upgrade head` is the source of truth for
schema evolution going forward.
