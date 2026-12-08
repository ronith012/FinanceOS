# Contributing to FinanceOS

Thanks for your interest in FinanceOS. This is a solo/portfolio project,
but contributions, bug reports, and suggestions are welcome.

## Getting set up

Follow the setup instructions in [`README.md`](README.md) to get the
backend, frontend, and (optionally) the Tauri desktop shell running
locally.

## Project layout

```text
apps/desktop/              # React + TypeScript UI, packaged as a Tauri 2 desktop app
apps/desktop/src-tauri/    # Rust Tauri host — spawns the FastAPI sidecar on launch
services/api/financeos/    # FastAPI service: domain rules, persistence, API
services/api/migrations/   # Alembic migrations
fixtures/synthetic/        # Synthetic, documented known-answer fixtures
tests/{unit,integration}/  # pytest suite
docs/                       # backlog-status.md, known-limitations.md
```

See [`docs/backlog-status.md`](docs/backlog-status.md) for what's done vs.
partial, and [`docs/known-limitations.md`](docs/known-limitations.md) for
known gaps — both are good places to find work worth picking up.

## Before you start

- For anything beyond a small fix, open an issue first to discuss the
  approach — especially for changes to the domain rules (ledger,
  valuation, metrics), which are deliberately conservative and
  deterministic.
- Check `docs/backlog-status.md` so you don't duplicate in-progress work.

## Making changes

- **Backend:** follow existing patterns in `services/api/financeos/` —
  domain logic stays pure and Decimal-based (see `domain/decimal_rules.py`),
  persistence is SQLAlchemy models + Alembic migrations, and API routes are
  thin wrappers over `services/`.
- **Schema changes:** add an Alembic migration under
  `services/api/migrations/versions/` rather than relying on
  `metadata.create_all()`.
- **Frontend:** React + TypeScript in `apps/desktop/src`; charts use
  Recharts (see `apps/desktop/src/features/portfolio/`).
- Keep PRs focused — one logical change per PR.

## Tests

All new behavior should have tests. Known-answer fixtures
(`fixtures/synthetic/`) are the preferred way to test domain logic
end-to-end.

```bash
source services/api/.venv/bin/activate
python -m pytest
```

Please make sure the full suite passes before opening a PR.

## Commit messages

Use a short, imperative summary line, optionally referencing the relevant
backlog ID(s) in parentheses, e.g.:

```text
Wire change/percent, margin_percent, and ratio into analysis-runs (FOS-024)
```

## Opening a PR

- Describe what changed and why.
- Note any backlog IDs affected, and update `docs/backlog-status.md` if
  your change moves an item from "Partial"/"Not started" to "Done" (or
  vice versa).
- If you're intentionally leaving a gap, add a note to
  `docs/known-limitations.md` rather than leaving it silently incomplete.

## Code of conduct

Be respectful and constructive. No harassment, no personal attacks —
disagree about code, not people.
