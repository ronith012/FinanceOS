# Backlog status after this increment

Status against the IDs in `../07-backlog-roadmap.md`. "Partial" means the
core behavior exists and is tested, but the acceptance criterion is not
fully met (see `known-limitations.md` for why).

| ID | Task | Status | Note |
|---|---|---|---|
| FOS-001 | Repo structure, license, CI | Partial | Layout + git repo done; no CI, license, or CODEOWNERS yet |
| FOS-002 | Domain IDs, decimal/API conventions | Done | `ids.py`, `decimal_rules.py`, `errors.py`, `/api/v1` |
| FOS-003 | Tauri 2 + React shell | Done | Real Tauri 2 project in `apps/desktop/src-tauri`; `cargo check` and a live `tauri dev` run verified |
| FOS-004 | FastAPI sidecar + lifecycle handshake | Partial | Rust host spawns `financeos.main`, reads the `{port,token}` handshake, exposes it via command+event, kills the child on window close; no restart-on-crash or dev-mode orphan cleanup (see known-limitations.md) |
| FOS-005 | Typed API client + contract check | Partial | Hand-written TS client; no OpenAPI codegen/diff in CI |
| FOS-006 | Workspace location selection + diagnostics | Not started | |
| FOS-007 | Global search/command palette | Not started | |
| FOS-010 | SQLAlchemy models + Alembic + FK | Done | `persistence/schema.py`, `migrations/versions/0001_initial_schema.py` |
| FOS-011 | Content-addressed archive + manifest | Partial | Write/read/verify by sha256 done; no orphan-temp cleanup or backup manifest; concurrent-write race on identical bytes fixed (chaos-tested, see below) |
| FOS-012 | Synthetic fixtures + known-answer set | Done | `fixtures/synthetic/` |
| FOS-013 | CSV parser + preview | Done | `domain/csv_parser.py`, unit-tested |
| FOS-014 | JSON/JSONL parser | Partial | Parses + flattens; depth/size limits not yet enforced |
| FOS-015 | Import mapping UI | Partial | Functional mapping form; no mapping-revision history |
| FOS-016 | Validation engine + issue report | Done | `domain/validator.py` + UI issue list |
| FOS-017 | Transactional commit + partial-row mode | Done | `services/import_service.py::commit`; now guards against double-commit and leaves a crashed commit retryable rather than stuck (chaos-tested, see below) |
| FOS-018 | Dataset browser | Partial | List/browse/provenance done; no column filters or custom sort |
| FOS-019 | Provenance panel | Done | `GET /records/{rid}/provenance` + UI trace button |
| FOS-020 | Decimal parser/serializer | Done | `domain/decimal_rules.py`, unit-tested |
| FOS-021 | Unit/currency compatibility | Partial | Currency isolation enforced; `scale_power10` now normalizes exactly before arithmetic (see known-limitations.md); unit dimension is still exact-label match only |
| FOS-022 | Date/period parser + TZ policy | Done | `domain/dates.py`, unit-tested |
| FOS-023 | Metric registry: count/sum/mean/min/max | Done | `domain/metrics.py`, wired to `/analysis-runs` |
| FOS-024 | change/percent/margin/ratio | Done | Wired to `/analysis-runs` via `period_field_id` / `numerator_field_id` / `denominator_field_id`; `scale_power10` is now applied before arithmetic (see known-limitations.md); remaining gap is multi-dataset/`period_order` |
| FOS-025 | Persist run + lineage | Done | For all four wired metric shapes (aggregate, period, row-ratio) |
| FOS-026 | Lineage resolver + export manifest | Partial | Lineage edges stored; no CSV/JSON export endpoint yet |
| FOS-027 | Analysis builder UI | Partial | Minimal metric-runner UI; no pre-run compatibility warning |
| FOS-028 | Recharts visualizations | Partial | Bar chart of analysis-run results, a portfolio valuation trend line, and an allocation pie chart; no other chart types yet |
| FOS-030–039 | AI adapter, packaging, CI gates | Partial | Provider protocol + fake provider, context/consent/citation flow, and assistant UI are done (FOS-030/031/033/034); real provider adapter + OS keychain integration (FOS-032) and CI gates deliberately deferred — see known-limitations.md |
| FOS-040 | Portfolio/instrument/txn/price/valuation schema | Done | `persistence/schema.py` |
| FOS-041 | Instrument/txn entry + import mapping | Done | Manual entry via API/UI, plus `POST /portfolios/{pid}/transactions/import` mapping a committed dataset's rows to ledger entries with source linkage |
| FOS-042 | Pure portfolio ledger | Done | `domain/ledger.py`, known-answer tested; oversell check now holds under concurrent writes via a per-portfolio lock (chaos-tested, see below) |
| FOS-043 | Price import + as-of valuation | Done | Manual price entry, `POST /portfolios/{pid}/prices/import` dataset mapping, and the valuation engine, all exercised by `test_transactions_and_prices_csv_import_known_answer` |
| FOS-044 | Portfolio pages | Partial | Transactions/positions/valuation shown; no allocation view |
| FOS-045 | Synthetic portfolio fixture + regression suite | Done | `fixtures/synthetic/portfolio_*.csv`, `tests/unit/test_ledger.py`, `test_valuator.py` |

## What's genuinely done this increment

A working vertical slice: CSV/JSON/JSONL import → raw/normalized/derived
separation → atomic commit with full provenance → deterministic Decimal
metrics with lineage → a from-scratch portfolio ledger (weighted-average
cost basis, per-currency cash, oversell rejection) → as-of valuation with
explicit missing/stale/mismatched-price states → all exercised through a
real FastAPI service with ephemeral-token auth, backed by SQLite via
Alembic-versioned migrations, and driven end-to-end through a web UI. 99
automated tests pass (`pytest`), including an integration test that
reproduces the documented known-answer portfolio fixture through the full
HTTP API.

## Concurrency hardening (chaos testing)

A chaos-engineering test plan written for a distributed microservices setup
(Toxiproxy, Kafka, Chaos Mesh) was adapted to this single FastAPI+SQLite
process and exercised via a new `tests/chaos/` suite. Three genuine
concurrency bugs were found and fixed, none caught by the existing
sequential tests:

- `SourceArchive.write()` crashed under two concurrent writes of identical
  bytes (shared temp filename) — fixed with a per-call-unique temp name.
- `ImportService.commit()` had no guard against being committed twice for
  the same `import_id`, and a first attempt at that guard could leave a
  commit that crashed mid-transaction permanently stuck — fixed by holding
  one lock across the whole check-write-remove sequence, clearing the
  staged import only once its write actually succeeds.
- `PortfolioService.add_transaction`/`import_transactions` validated a
  candidate transaction against a ledger snapshot read before the write,
  with no lock spanning the read and the write — a gap that could let two
  concurrent "sell full position" requests both pass the oversell check —
  fixed with a per-portfolio lock.

Also tested, and found already sound: connection-pool behavior under a
concurrent request burst, in-memory staged-import loss on a simulated
process restart, and lock release under combined load + failure (no
cascading effect across portfolios). One scenario (network faults between
services) has no equivalent in this architecture and was left untested
rather than faked — see `known-limitations.md` for why.

## Suggested next slice

1. A real AI provider adapter + OS keychain credential integration
   (FOS-032) — the only deliberately deferred part of the AI slice; the
   protocol, context/consent/citation flow, and UI (FOS-030/031/033/034)
   are done against a deterministic fake provider.
2. More Recharts visualizations (FOS-028) — e.g. a multi-portfolio comparison
   view, or breaking the allocation chart down by asset type/currency.
3. The dev-mode hot-reload sidecar-process leak (see known-limitations.md)
   — low-priority cleanup; doesn't affect `tauri build` or normal usage,
   only iterative `tauri dev` editing sessions.
