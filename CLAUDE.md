# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository layout

This repo has two unrelated layers:

- **`himalayan-arb/`** — the actual application: a Python price-forecasting system for
  Nepal/India cash crops (cardamom, ginger, broom grass). This is where almost all code work happens.
- **`.kiro/`, `aidlc-docs/`, `Journey/`, `Talk/`** — the AI-DLC (AI-Driven Development Lifecycle) scaffold
  and its generated narrative docs. `.kiro/steering/` defines a Kiro-CLI workflow (Inception →
  Construction → Operations); `aidlc-docs/` holds the locked requirements/design spec generated from it;
  `Journey/` is a human-readable narrative of decisions made during that process (see
  `Journey/06-decision-log.md` for numbered decisions like D-11, D-14 referenced in code comments).
  Treat these as background/history, not something to edit unless asked.
- **`labs/snyk-lab/`** — an unrelated standalone vulnerable Node.js app for security-lab exercises.

All commands below assume `cd himalayan-arb` first.

## Common commands

```bash
make bootstrap        # pip install -e '.[dev]'
make demo              # init-db + ingest (live) + forecast + dashboard — full E2E
make demo-offline      # init-db + ingest-fixture + seed-synthetic + forecast + dashboard — no network

make init-db           # create tables + seed reference data
make ingest            # live Spices Board fetch (make ingest-live SOURCE=<name> for others)
make ingest-fixture    # parse the checked-in fixture HTML, no network
make backfill          # backfill Spices Board auction archive (PAGES=30; idempotent)
make ingest-dry SOURCE=<name>   # fetch+parse without persisting
make seed-synthetic    # 60 days of DEMO-ONLY synthetic history (seed=42)
make forecast          # run the rules-based Layer A + Layer C forecast
make dashboard         # streamlit run dashboard/app.py  → http://localhost:8501
make scheduler         # local-dev polling daemon (python -m worker.scheduler)

make test              # pytest -v (full suite)
pytest tests/test_forecast.py -v              # single file
pytest tests/test_forecast.py::test_name -v   # single test
make lint              # ruff check . && ruff format --check .
make format            # ruff format .
make clean             # wipe caches + data/*.db (asks first if you have local data you care about)
```

Optional install extras: `pip install -e '.[infra]'` is required only to touch `infra/` (CDK
app / `cdk synth` / `pytest infra/tests`) — kept out of the base install so runtime containers
stay small.

### Backtest gate (required for certain PRs)

Any PR touching `forecast/**`, `extraction/prompts.py`, or `backtest/scenarios.py` **must** run:

```bash
python -m scripts.run_backtest --scenario historical_shocks_v1 --layer-b disabled --output backtest_report.md
```

and attach the resulting report. Baseline hit-rate on `historical_shocks_v1` (9 events, rules-only)
is ~44%. A drop of more than −5pp vs the previous `backtest_report.md` on `main` should block the
merge (see `himalayan-arb/README.md` "Backtest CI Discipline" for full rationale — unit tests verify
plumbing, only the backtest harness verifies the model didn't get worse at catching real shocks).

## Architecture

### Status

Live-data stage: Spices Board India large-cardamom ingestion works live against
`daily-price-large.html` (post-2026 long-format auction archive; the legacy wide-format parser is
kept as fallback), with ~4,100 real auction records (2015–2026) backfillable via `make backfill`.
Kalimati ginger prices come from the official kalimatimarket.gov.np page (Devanagari-numeral HTML
parser); the community wrapper API is a dead-but-kept fallback. LLM extraction and Layer B reasoning
are built but dormant until `ANTHROPIC_API_KEY` is set; Agmarknet needs `AGMARKNET_API_KEY` — see
`SETUP.md` for exactly which env var/key unlocks which unit.

Forecast momentum is computed **per market** (median deviation across markets in Layer A,
majority vote in Layer C) — markets trade at persistently different levels, so pooled cross-market
series fabricate momentum. Don't reintroduce pooled latest-vs-MA comparisons.

### Data flow (evidence-ledger pattern)

Everything pivots around one append-only fact table, `price_facts` (`shared/models.py`). Rows are
**never updated or deleted** — corrections insert a new row and set `superseded_by_id` on the old
one. This invariant is enforced by the ingestion/extraction layer, not the DB.

```
ingestion/*.py  →  price_facts (append-only)  →  forecast/engine.py  →  forecasts table
   (scrapers)         + articles (news,             (Layer A+B+C)         (cited by
                        pre-extraction)                                    evidence_fact_ids)
extraction/agent.py reads `articles` → LLM-extracts → writes more price_facts
reconciliation/agent.py reads price_facts → flags disagreements → conflicts table
backtest/harness.py replays historical events through forecast/engine.py → backtest_runs
alerting/service.py runs rules over the above tables → alerts_sent (deduped)
dashboard/app.py (Streamlit) reads everything, is the only UI
backend/app.py (FastAPI) exposes forecasts/conflicts/events/backtest as JSON routes
```

Every `Forecast` row cites the exact `price_facts.id` list it was derived from
(`evidence_fact_ids`) — this is how the dashboard renders a "why" panel and how backtests replay
old forecasts point-in-time.

### Forecast engine layering (`forecast/`)

`forecast/engine.py:forecast_price()` is a pure function (no DB/HTTP, clock injected via `now`)
that orchestrates three layers and reconciles them:

- **Layer A** (`forecast/rules.py`) — deterministic rules on trailing price data (moving averages,
  momentum bands, staleness/sparse-data checks). Always runs; **dominates the final direction**.
- **Layer C** (`forecast/baseline.py`) — naive + seasonal-naive baseline directions, used only to
  corroborate/contradict Layer A (disagreement downgrades confidence one notch).
- **Layer B** (`forecast/layer_b.py`, optional, off by default) — LLM reasoning via LangGraph/
  langchain-anthropic. Never overrides Layer A's direction; only bumps/downgrades confidence based
  on agreement, and its narrative is preserved in `layer_b_output` for audit. Enable with
  `layer_b_enabled=True` + an `llm_client`.

`Direction.INSUFFICIENT_SIGNAL` is a first-class outcome (fewer than 5 facts in trailing 21 days) —
the engine refuses to guess rather than emit a low-confidence directional call.

### Ingestion (`ingestion/`)

One module per source, each returning normalized `PriceFact`/`Article` candidates:
`spices_board.py` (MVP-Zero, HTML scrape), `agmarknet.py` (data.gov.in API, requires
`AGMARKNET_API_KEY`), `kalimati.py` (best-effort, treats unreachable as empty, never raises),
`kathmandu_post.py` (RSS → `articles` table, pending LLM extraction). `ingestion/store.py` is the
shared persistence path (`store_facts` / `store_articles`).

`worker/scheduler.py` is the **local-dev only** polling daemon — it reads `sources_registry` for
enabled sources due per their `poll_frequency_hours`, and calls the matching fetcher from
`default_fetchers()`. In AWS the same fetchers are invoked by one EventBridge cron rule per source
instead (see `worker/scheduler.py` module docstring).

### Database (`shared/models.py`, `shared/db.py`)

SQLAlchemy 2.0 typed declarative models (`Mapped[T]` + `mapped_column`, never legacy `Column()`),
written to run unchanged on SQLite (local dev) and Postgres 16 (`docker-compose.yml` provides one).
Portability rules baked into every model: portable column types only, `Enum(..., native_enum=False)`
so enums land as `VARCHAR + CHECK` on both engines, explicit `CheckConstraint`s for range invariants,
UTC tz-aware `DateTime(timezone=True)` everywhere (naive datetimes are a bug). Migrations live in
`migrations/` (Alembic). Key tables beyond `price_facts`: `sources_registry` + `ingestion_runs`
(scraper audit trail), `forecasts`, `articles`, `event_calendar` (draft→active→expired workflow for
harvest/festival/policy events that bias forecasts), `conflicts` (reconciliation output),
`llm_calls` (cost/audit ledger for every LLM call, real or mocked), `backtest_runs` +
`backtest_results` + `event_predictions`, `alerts_sent` (dedup ledger).

### Config (`shared/config.py`)

Single `Config` (pydantic-settings, reads `.env`) is the **only** place runtime values may live —
no hardcoded URLs, regions, account ids, or credentials anywhere else (see "Design non-negotiables"
below). AWS region/account are never read from `Config` directly — they're resolved dynamically at
call time via `resolve_aws_region()` / `resolve_aws_account_id()` (env vars → boto3 session →
`sts:GetCallerIdentity`), and the code raises `ConfigurationError` rather than silently defaulting
to `us-east-1` (decision D-14). `SETUP.md` is the source of truth for which external key is needed
at which unit/sprint — check it before assuming a feature needs a key.

### Backend/dashboard split

`backend/` is a FastAPI app (`backend/app.py:create_app()`) exposing forecasts/conflicts/events/
backtest as JSON routes — it's an app *factory*, not a singleton, so tests can inject a fake session
dependency. `dashboard/app.py` is a Streamlit app that is currently the primary UI (6 tabs: Latest
Forecasts, Price History, Raw Facts, Conflicts Inbox, Event Calendar, Backtest Report — see
`himalayan-arb/README.md` for the full tab-by-tab breakdown) and reads the DB directly rather than
going through the backend API.

### Backtest harness (`backtest/`)

Replays hand-compiled historical shock events (`backtest/scenarios.py`) against the current forecast
engine under strict point-in-time discipline: `BacktestHarness` hard-asserts no fact with
`fetch_date >= event_date` reaches the forecast callable, and `freezegun` locks `datetime.now()` to
`event_date - lead_time_days` during the call — eliminating look-ahead leakage and staleness-rule
clock-cheating. This is distinct from `event_predictions` (ties predictions to `event_calendar`
rows); `backtest_results` ties predictions to the hand-compiled scenarios and carries the extra
per-event fields (magnitude, confidence, staleness) the harness needs.

## Design non-negotiables (from `himalayan-arb/README.md`)

1. **Zero hardcoded values** — every URL/region/account id/credential/tuning knob lives in
   `shared.config.Config` or is resolved dynamically.
2. **Explicit `TODO(config)` markers** for every deferred external dependency, cross-referenced
   against `SETUP.md`.
3. **Fully tested** — every component has unit tests plus an end-to-end integration test that
   actually runs (`make test`).

## Testing notes

- `tests/conftest.py` auto-strips host env vars (DB_URL, API keys, AWS vars, etc.) on every test via
  an autouse fixture, so tests never leak local `.env`/shell state — request `test_config` for a
  `Config` pointed at a fresh tmp SQLite DB.
- Synthetic demo data (`make seed-synthetic`) is never confused with real data: it carries
  `source_tier=5` and an `extraction_note` saying "DEMO ONLY".
- Ruff config: line-length 100, target py312, rule sets `E, W, F, I, UP, B, SIM`.


---

<!-- AWS Agent Toolkit — appended rules (source: aws/agent-toolkit-for-aws rules/aws-agent-rules.md) -->

# AWS Guidance

- Prefer the AWS MCP Server for AWS interactions — it provides sandboxed
  execution, observability, and audit logging. If unavailable, use the
  AWS CLI directly.
- Before starting a task, check whether a relevant AWS skill is available.
  Load the skill with `retrieve_skill` and prefer its guidance over
  general knowledge.
- When uncertain about specific AWS details (API parameters, permissions,
  limits, error codes), verify against documentation rather than guessing.
  State uncertainty explicitly if you cannot confirm.
- When creating infrastructure, prefer infrastructure-as-code (AWS CDK or
  CloudFormation) over direct CLI commands.
- When working with infrastructure, follow AWS Well-Architected Framework
  principles.
- Do not use em dashes in AWS resource names or descriptions. Use
  hyphens instead.

## Secret Safety

- MUST load the `aws-secrets-manager` skill first for any secret,
  credential, API key, token, or password task. MUST NOT call
  `secretsmanager get-secret-value` or `batch-get-secret-value`, and MUST
  NOT hit the Secrets Manager Agent daemon directly. MUST use
  `{{resolve:secretsmanager:secret-id:SecretString:json-key}}` with
  `asm-exec` so the secret resolves at runtime without entering context.
