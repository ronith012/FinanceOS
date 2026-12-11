# Known limitations of this increment

This increment implements a real, tested vertical slice of FinanceOS
end-to-end (domain rules → FastAPI service → SQLite persistence → a web UI
driving the golden workflow). It deliberately does **not** implement the
full MVP in `../01-prd.md` (none of the eight weeks could fit in one
increment). What's here, what's stubbed, and why:

## AI adapter/consent/answer flow is implemented, minus a real provider (FOS-030..034)

`services/api/financeos/domain/ai_provider.py` defines the `AIProvider`
protocol (`complete(request, cancel_event) -> AIProviderResponse`, with
timeout/cancel/error raised as typed `ProviderError` subclasses and
prompt/completion token counts always returned) plus a deterministic
`FakeProvider` - no network call is made anywhere in this slice.
`domain/ai_context.py`'s `ContextBuilder` reads only accepted,
`status='valid'` normalized values, builds one citation per value (capped
at 25 records/dataset and a 32k-token budget per `04-api-contracts.md`
#7), and hashes `{provider_id, model_id, question, dataset_ids,
context_text}` into the `context_hash` that binds a consent - any change
to any of those recomputes to a different hash. `domain/ai_citation_validator.py`
strips any citation id a provider response didn't actually receive in its
context (fabricated or out-of-scope) and marks a claim with zero
remaining citations `unsupported` rather than showing it as verified.
`services/ai_service.py` orchestrates: `build_context_preview` (no
provider call, no DB write - "default sends nothing" is literal), then an
explicit `POST /api/v1/ai/consents`, then `ask()`, which **recomputes**
the context from the current question/scope/provider and compares the
hash against the stored consent rather than trusting anything the caller
sent - a changed question/scope/provider is rejected as `CONSENT_REQUIRED`
automatically, with no separate "did it change" check needed. History
(`ai_conversation`/`ai_message`/`ai_citation`) is written only when the
caller opts in with `save_enabled`, and AI output is never written to
`normalized_value`/`derived_value`. `apps/desktop/src/features/ai/AIPanel.tsx`
shows the exact provider, context hash, estimated tokens, and the full
redacted context text before the one "I consent" action that also sends
the request, and a "Clear history" control that calls
`DELETE /api/v1/ai/conversations/{cid}`.

Verified via 19 new automated tests (provider contract without network,
context-hash determinism/invalidation, citation stripping, and a full
API-level consent→ask→citation→re-consent-required→clear-history journey
with `FakeProvider`, including its `__ERROR__` trigger) plus a live run:
dev server + real FastAPI backend, a seeded synthetic dataset, previewing
context (16 citations, exact hash shown), granting consent, getting a
cited "answered" response, and clearing history, all through the actual
browser UI.

**Not done - FOS-032 is deliberately out of scope for this slice:**
- **No real network provider adapter.** Only `FakeProvider` exists.
  Implementing a real provider (e.g. an HTTPS call to an LLM API) is
  explicitly deferred because the project's own testing rule
  (`06-security-testing.md`: "Provider tests use deterministic fakes;
  optional manual integration test requires explicit local operator
  setup") and the "synthetic data only, no real credentials" constraint
  for this increment rule out exercising one meaningfully here.
- **No OS keychain/Credential Manager/Secret Service integration**, since
  there is no real provider credential to store. `list_providers()`
  returns only the fake provider's id/model - no secret fields exist to
  leak in the first place.
- **Citation excerpts are plain field=value strings**, not natural-language
  grounded summaries a real LLM would produce - acceptable for a
  deterministic fake, not representative of real provider output quality.

## The Tauri shell is now real (FOS-003/004)

`apps/desktop/src-tauri/` is a working Tauri 2 project (Rust toolchain
installed via rustup, scaffolded with `npx tauri init`, then hand-wired).
`src/lib.rs` spawns `services/api/.venv/bin/python -m financeos.main` as a
managed child process on startup, reads its `{"port":...,"token":...}`
stdout handshake line, and exposes it to the frontend through a
`get_connection` command plus a `sidecar-ready` event
(`apps/desktop/src/lib/tauri/sidecar.ts`). `App.tsx` uses this
automatically when running inside Tauri (`isTauri()`) and only falls back
to the manual-paste `ConnectionSettings` form when run as a plain
browser tab against the Vite dev server. The child sidecar is killed when
the main window is destroyed. CSP stays restrictive and
`capabilities/default.json` grants only `core:default` — the webview has
no filesystem/shell access, matching `06-security-testing.md`.

Verified live: `cargo check` and `tsc -b` both pass, and running
`npm run tauri dev` spawns the real `financeos.main` sidecar as a child of
the compiled Rust binary, which binds loopback-only, prints its handshake,
and correctly rejects unauthenticated requests
(`401 missing bearer session token`) until the emitted token is used.

One thing not solved here, left as a known gap:
- **Dev-mode hot-reload leaks sidecar processes.** `tauri dev`'s file
  watcher restarts the Rust binary by killing the old process outright
  (not via a window-close event), so the `on_window_event(Destroyed)`
  cleanup in `lib.rs` never runs for it and the old Python child is
  reparented to init rather than killed. This doesn't affect `tauri
  build` (no watcher, no repeated restarts) or normal app usage/quit —
  only iterative `tauri dev` editing sessions, where a stray
  `financeos.main` process can accumulate per rebuild.

## Fixed: the sidecar is now bundled as a real Tauri binary (packaging)

A release build no longer assumes a `.venv` exists on the machine.
`services/api/build_sidecar.py` freezes `services/api/sidecar_entry.py`
(a thin wrapper around `financeos.main.main()`) into a standalone,
dependency-free binary with PyInstaller (`--onefile`), named
`financeos-sidecar-<rust-target-triple>[.exe]` per Tauri's `externalBin`
convention, and drops it into `apps/desktop/src-tauri/binaries/`. It's
wired into `tauri.conf.json`'s `bundle.externalBin` and
`beforeBuildCommand` (so `npm run tauri build` runs it automatically),
and the `shell:allow-execute` capability in `capabilities/default.json`
scopes execution to that one sidecar.

The build script is a single cross-platform Python script (not a shell
script) because Windows's default shell can't execute a `.sh` file
directly; it resolves the venv's own `pyinstaller`/`python` under
`Scripts/` vs. `bin/` and adds the `.exe` suffix based on
`platform.system()`. `tauri.windows.conf.json` overrides
`beforeBuildCommand` with Windows-style backslash paths (Tauri merges
platform-specific config files over the base `tauri.conf.json`); a thin
`build_sidecar.sh` wrapper is kept for Unix muscle-memory
(`./build_sidecar.sh`) but just calls the `.py` script.

`lib.rs` now branches on `cfg!(debug_assertions)`:
- **Dev builds** (`tauri dev`) still spawn
  `services/api/.venv/bin/python -m financeos.main` directly
  (`spawn_sidecar_dev`), so editing the Python source takes effect on
  the next restart without rebuilding the PyInstaller binary — fast
  iteration is preserved.
- **Release builds** (`tauri build`) resolve and spawn the bundled
  binary through `tauri-plugin-shell`'s sidecar API
  (`spawn_sidecar_bundled`), reading its stdout/stderr via the plugin's
  async event channel instead of a raw `std::process::Child`. A new
  `SidecarChild` enum (`Dev` / `Bundled`) lets the existing
  `on_window_event(Destroyed)` cleanup kill either kind uniformly.

Verified live: `cargo build --release` + `npx tauri build --no-bundle`
produces `target/release/app` and a copied-alongside
`target/release/financeos-sidecar`; running the release binary spawns
the frozen sidecar (no Python process in the tree), which binds
loopback-only, serves `GET /health` (200), and rejects an unauthenticated
`GET /api/v1/capabilities` (401) exactly like the dev-mode sidecar. A
separate `cargo build` (debug) run confirmed the dev path is unchanged —
it still spawns `.venv/bin/python -m financeos.main`.

Two scoped simplifications, not general solutions:
- Only the current machine's host target triple
  (`aarch64-apple-darwin` here) is built and bundled; cross-compiling
  the sidecar for other platforms/architectures isn't set up.
- Only macOS and Windows are built and smoke-tested in CI (FOS-001); the
  sidecar/Tauri packaging pipeline hasn't been exercised on Linux.

## Fixed: analysis-run results now render as a chart (FOS-028)

`apps/desktop/src/features/data/AnalysisChart.tsx` adds a Recharts bar
chart under the existing results table in the dataset panel. It plots
every metric shape generically — aggregate (one bar per group), period
(one bar per period), and row-ratio (one bar per record) — by charting
`dimension_key` (shortened to its last `|`-separated component, e.g.
`period=2024-Q2` instead of the full `Acme Synthetic Corp|period=2024-Q2`)
against the parsed numeric `value`, with the result's currency/unit code
shown in the tooltip. Rows with a null `value` (an `issue_code` like
`ZERO_DENOMINATOR`) are excluded from the chart and counted in a note
below it, rather than plotted as zero.

Verified live: ran the full UI flow in a real browser against a real
backend — created a workspace, imported `company_revenue.csv`, ran
`sum` grouped by `company`, and confirmed the rendered bars' positions
match the results table exactly (Acme 2,200,000 vs. Globex 1,200,000).
`npm run build` (which runs `tsc -b` then `vite build`) also passes.

Not done: no chart type beyond a bar chart (no trend lines, no
portfolio allocation/valuation charts), and no per-chart-type dispatch
(a period-over-period run would arguably read better as a line chart
than bars) — see `backlog-status.md`'s "Suggested next slice".

## Not built: AI assistant (FOS-030..034)

Out of scope for this increment by design — it's week 7 of the roadmap.
`ai_conversation` / `ai_message` / `ai_citation` / `ai_consent` tables exist
in the schema (`financeos/persistence/schema.py`) so later work has
somewhere to land, but there is no provider adapter, consent flow, or
context builder yet.

## Transactions/prices CSV import mapping is now wired (FOS-041/043)

`POST /api/v1/portfolios/{pid}/transactions/import` and
`POST /api/v1/portfolios/{pid}/prices/import` map an **already-committed,
normalized dataset's** records into ledger transactions / price
observations, via a caller-chosen `field_mapping` (ledger field name ->
`dataset_field_id`), each written row carrying `source_record_id` back to
its originating dataset record (`PortfolioService._load_mapped_rows` /
`import_transactions` / `import_prices` in
`financeos/services/portfolio_service.py`). This reuses the existing
CSV/JSON/JSONL import pipeline for parsing/normalization/provenance — the
import endpoints only do the dataset-record -> ledger-row mapping step, not
a second file parser. `fixtures/synthetic/portfolio_transactions.csv` and
`portfolio_prices.csv` are the known-answer fixtures, now exercised through
this exact pipeline by
`tests/integration/test_golden_journey.py::test_transactions_and_prices_csv_import_known_answer`
and verified live through the UI's new "Import from dataset" section in
`PortfolioPanel.tsx`.

Two scoped design choices, documented rather than hidden:
- **Transactions are order-dependent** (oversell detection, weighted-average
  cost basis), so `accept_mode='all_valid'` processes rows in `occurred_at`
  order and skips a row only if it alone would violate the ledger (not an
  arbitrary "first N rows" cutoff); `accept_mode='all_or_nothing'` rejects
  the whole import (0 rows written) if *any* row is structurally or ledger
  invalid, mirroring the existing dataset-commit contract
  (`import_service.py::commit`). Price-observation import has no such
  ordering dependency, so both modes are straightforward per-row
  accept/reject.
- **Instrument identity defaults**: the import contract's field mapping
  only *requires* `instrument_symbol` for buy/sell/price rows (matching
  `04-api-contracts.md`'s "map imported records" framing, not every
  instrument field). When `instrument_display_name`,
  `instrument_asset_type`, or `instrument_quote_currency` aren't mapped to
  a column, they default to the symbol, `"equity"`, and the row's
  `currency_code` respectively — a reasonable default for the common case
  (one currency, one asset class per file), not a general instrument
  metadata inference engine.

## Period-over-period and ratio metrics are now wired (FOS-024)

`change_absolute`/`change_percent` (via `value_field_id` + `period_field_id`,
ordered chronologically within each `group_by_field_ids` group) and
`margin_percent`/`ratio` (via `numerator_field_id` + `denominator_field_id`,
read from the same record, with `group_by_field_ids` only labeling results)
are wired into `POST /api/v1/workspaces/{wid}/analysis-runs` and exercised
end-to-end by `tests/integration/test_golden_journey.py` against
`fixtures/synthetic/company_revenue.csv` and the new
`fixtures/synthetic/company_margin.csv`. A group/period combination with
more than one row is rejected (`VALIDATION_ERROR`) rather than picking an
arbitrary row, per `05-data-rules.md` §5. Not yet done: multi-dataset
comparisons (the spec's `dataset_ids` list is still implicitly single-dataset
here, matching the rest of this slice), and the `parameters.period_order`/
`zero_baseline` knobs shown in `04-api-contracts.md` §5 are accepted by
neither old nor new code paths — periods are always ordered chronologically
ascending.

## Fixed: `scale_power10` is now applied before arithmetic

All three metric shapes in `financeos/domain/metrics.py` now canonicalize
each value (`value * 10**scale_power10`, via the existing
`scale_by_power10()` helper) before any addition, division, or comparison,
per `05-data-rules.md` #3 ("values are converted exactly to canonical base
unit using decimal power-of-ten scaling"):

- `sum`/`mean` canonicalize every input before combining; the result's
  `scale_power10` is `0` (it's a true base-unit amount, not one original
  display value).
- `min`/`max` compare canonical amounts to find the extreme, but return
  that entry's *own* original value and scale unchanged — min/max surface
  a real data point, not a derived combination, so its display scale is
  preserved for lineage.
- `change_absolute`/`change_percent` now take the current period's and the
  previous period's units separately (`metric_change_absolute(current,
  previous, current_unit, previous_unit)`) and canonicalize each before
  subtracting, instead of assuming both periods share one scale.
- `margin_percent`/`ratio` canonicalize numerator and denominator
  independently before dividing; `analysis_service._run_row_ratio` no
  longer rejects a run just because numerator/denominator display scales
  differ (that stopgap check is removed — it's handled correctly now).

Covered by new unit tests in `tests/unit/test_metrics.py` (mixed-scale
sum/mean/min/max, cross-period change with differing scale, ratio with
differing scale) and the existing full suite (71 tests) still passes.

## A real design boundary, not a bug: currency is column-level metadata

During manual smoke testing, importing `company_revenue.csv` (USD and EUR
rows mixed in one `revenue` column, with currency recorded in a separate
text column) and mapping `revenue` as plain `decimal` produced a sum across
both currencies. This is **not** a violation of "no cross-currency
aggregation" — the field-mapping model in `04-api-contracts.md`
(`FieldMapping.currency_code`) assigns one currency per *column*, not per
*row*; a bare `decimal` field is just a number by the user's own mapping
choice, and FinanceOS never infers currency from a data cell (correctly:
`05-data-rules.md` §3 says "symbols ... do not establish a code"). The
cross-currency block actually fires when two *already-normalized*
`currency_amount` values carry different `currency_code` metadata
(exercised by `tests/unit/test_metrics.py::test_sum_rejects_mixed_currency`
and in the ledger's per-currency cash buckets). Real multi-currency source
files should be split into one currency-pure import per currency, or the
"declare currency from another field" indirection should become an
explicit, reviewed product decision before being implemented — it isn't
in `05-data-rules.md` today.

## Staged imports are in-process memory, not crash-safe

`ImportService._staged` (preview → validate, before commit) lives in the
FastAPI process's memory, not the database. If the service restarts
between preview and commit, the staged import is lost (the user re-selects
the file). This matches `02-architecture.md` §4's description of staging
("Backend stages the file... Commit begins a DB transaction") but doesn't
yet implement the orphan-temp-file cleanup and crash-recovery guarantees in
`FOS-011`/`FOS-037` for the pre-commit window.

## Chaos scenario "network faults between services" has no equivalent here

A chaos-engineering test plan (Toxiproxy packet loss/latency between an
order service and a payment service, plus Chaos Mesh/LitmusChaos/Pumba for
broader fault injection) was adapted to this codebase and exercised via
`tests/chaos/`. Five of its six scenarios mapped onto something real and
testable here — concurrent writes to the same portfolio/import (FOS-042,
FOS-017), a dropped connection mid-transaction (FOS-017), a load burst
against the connection pool, in-memory staged-import loss on a simulated
restart (same gap as "Staged imports are in-process memory" above), and
lock release under combined load + failure.

The "network faults between services" scenario does not map onto anything
that exists: FinanceOS is one FastAPI process behind one Tauri sidecar
handshake, with no second backend service to lose contact with. The only
genuine network hop in this architecture — Tauri's Rust host talking to the
Python sidecar over loopback HTTP (FOS-004) — isn't reachable from the
Python test suite, and writing a Python-side test that merely re-injects a
dropped connection would just duplicate the mid-transaction test already
covering FOS-017 under a misleading label. This is recorded as a genuine
gap rather than closed with a fabricated test: if FinanceOS ever grows a
real second network-separated component (e.g. a remote sync service), this
scenario should be revisited against it directly.

## No Alembic autogenerate diffing in CI yet

`migrations/versions/0001_initial_schema.py` creates the schema by calling
`metadata.create_all()` rather than listing `op.create_table(...)` calls
one by one. It is a real, versioned Alembic migration (`alembic upgrade
head` works), but future schema changes should add proper incremental
`op.*` migrations rather than relying on `create_all` for everything.
