# himalayan-arb

**Status:** MVP-Zero (cardamom only, Spices Board only, SQLite, rules-based forecast)

`himalayan-arb` is a runnable end-to-end price-forecasting slice for large
cardamom (*Amomum subulatum*, grades Badadana / Chotadana). It scrapes the
Spices Board India daily price page, stores prices in SQLite (Postgres-ready
via SQLAlchemy 2), applies a rules-based Layer A + Layer C forecast (no LLM
yet), and serves the result on a Streamlit dashboard. Higher-level narrative,
sprint plan, and decision log live in [`../Journey/`](../Journey/00-README.md).

---

## Quick start

```bash
make bootstrap   # pip install -e '.[dev]'
make demo        # init-db + ingest + forecast + dashboard  (full MVP-Zero E2E)
```

Then open <http://localhost:8501>.

Individual targets are available (`make init-db`, `make ingest`,
`make forecast`, `make dashboard`, `make test`, `make lint`, `make format`,
`make clean`). Run `make help` for the full list.

---

## Running MVP-Zero

Full step-by-step commands (equivalent to `make demo`, expanded):

```bash
cd himalayan-arb
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'

make init-db          # creates SQLite schema + seeds reference tables
make ingest           # fetches Spices Board LIVE and stores today's prices
make forecast         # runs rules-based Layer A + Layer C forecast
make dashboard        # opens Streamlit at http://localhost:8501
make test             # runs the full test suite
```

### Offline / demo mode (no live HTTP)

If you want a self-contained run — useful in CI, on a plane, or before
committing changes — the fixture-based flow ingests the checked-in
`tests/fixtures/spices_board_sample.html` and seeds 60 days of clearly-marked
**synthetic** history (deterministic, seeded with `random.Random(42)`) so
the forecast engine has enough trailing data to produce a directional call.

```bash
make init-db
make ingest-fixture   # parses the fixture HTML — no network required
make seed-synthetic   # DEMO ONLY — 60 days of synthetic history, seed=42
make forecast
make dashboard

# Or in one shot:
make demo-offline
```

**Synthetic rows are never confused with real ones:** they carry
`source_tier=5` and an explicit `extraction_note` saying "DEMO ONLY".

---

## Running the Dashboard

The Streamlit dashboard (Dashboard v2, U9) exposes six tabs plus a status
sidebar.  Start it with `make dashboard` or, for direct invocation:

```bash
streamlit run dashboard/app.py
```

Then open <http://localhost:8501>.

**Tab layout**

| # | Tab              | What it shows                                                                                                             |
|---|------------------|----------------------------------------------------------------------------------------------------------------------------|
| 1 | Latest Forecasts | One row per (commodity, grade, horizon); filter by any of them; colored confidence badges; **Mark reviewed** action per row; staleness banner. |
| 2 | Price History    | Line chart per (commodity, grade) with 7d / 30d / 90d / 1y / all zoom; overlays active event-calendar entries; annotates unresolved reconciliation conflicts. |
| 3 | Raw Facts        | Filterable table of the most recent 200 `price_facts` rows.                                                                |
| 4 | Conflicts Inbox  | Unresolved reconciliation conflicts with per-row expandable fact detail, category dropdown, **Resolve** with note.         |
| 5 | Event Calendar   | Read view of active + draft events, colored by `event_type`; **Add event** form (creates as draft); **Approve** / **Expire** buttons. |
| 6 | Backtest Report  | Latest `backtest_runs` summary (hit-rate / false-positive rate / avg latency); per-event predictions table; **Run new backtest** button (queues a background run and returns a run id). |

**Sidebar**

* System status — DB connected? last successful ingestion?
* Facts (active) and forecasts totals.
* LLM cost so far this calendar month (from `llm_calls`).
* Alert count in the last 24 hours (from `alerts_sent`).
* MVP-status badge — MVP-Zero / MVP+LLM / MVP+Backtest / Production.

**Alerting**

The alerting subsystem (`alerting/` package) runs alert rules on demand:

```bash
python -m scripts.run_alerts
```

Rules include stale-source detection, ingestion-failure streaks, high-confidence
forecast announcements (suppressed when unresolved conflicts touch the same
commodity/grade), conflict-age warnings, and an LLM daily-cost ceiling.  Alerts
are deduplicated against `alerts_sent` inside a 24-hour window and dispatched
via any configured channel (stdout, log file, SES email, Telegram, Slack).
Missing channel configuration is a no-op with a warning — never a crash.

---

## Directory guide

```
himalayan-arb/
├── SETUP.md              # External keys / accounts — when each is required
├── README.md             # (you are here)
├── pyproject.toml        # Python packaging, deps, ruff & pytest config
├── Dockerfile            # Multi-stage build, non-root runtime user
├── docker-compose.yml    # Optional Postgres + app stack for local dev
├── Makefile              # Developer entrypoints
├── .env.example          # Template — copy to `.env` and edit
├── .gitignore
├── shared/               # Config, logging, exceptions, DB models
├── ingestion/            # Spices Board scraper + normalisation
├── forecast/             # Rules-based forecast (Layer A + Layer C)
├── dashboard/            # Streamlit UI
├── scripts/              # CLI entry points (init_db, run_ingestion, ...)
├── migrations/           # Alembic migrations
├── tests/                # Unit + integration tests
└── data/                 # SQLite database at runtime (git-ignored)
```

---

## Where the docs live

| Purpose | Location |
|---|---|
| Product story / journey narrative | [`../Journey/`](../Journey/) |
| Locked requirements + design spec | [`../aidlc-docs/`](../aidlc-docs/) |
| External API keys / accounts you provide | [`./SETUP.md`](./SETUP.md) |

---

## Design non-negotiables

1. **Zero hardcoded values.** Every URL, region, account id, credential, or
   tuning knob lives in `shared/config.Config` or is resolved dynamically
   (see `resolve_aws_region()` / `resolve_aws_account_id()` per D-14). The
   codebase refuses to silently default to `us-east-1`.
2. **Explicit `TODO(config)` markers** for every deferred external
   dependency, cross-referenced against `SETUP.md`.
3. **Fully tested.** Every component has unit tests plus an end-to-end
   integration test that actually runs (`make test`).


---

## Backtest CI Discipline

The `backtest/` package (U7) replays hand-compiled historical shock events
against the current forecast engine under strict point-in-time discipline
and scores the results. It is the **validation gate before real capital**
is deployed against forecast outputs.

**Every PR that modifies any of:**

- `forecast/**`
- `extraction/prompts.py` (any file that shapes what the LLM sees)
- `backtest/scenarios.py`

**MUST run**:

```bash
python -m scripts.run_backtest --scenario historical_shocks_v1 \
    --layer-b disabled --output backtest_report.md
```

**...and attach the resulting `backtest_report.md` to the PR.**

### Why this matters

A single-character change in a prompt template, a subtly wrong band on
`MOMENTUM_7D_BAND_PCT`, or a tweak to the `RULE_SPARSE_DATA` cutoff can
silently regress the model's ability to catch historical shocks. Unit
tests won't catch it — they only verify the plumbing. Only the backtest
harness, replaying policy events like the January-2016 India-side ginger
border block or the FY 2025/26 cardamom Ramadan surge, will reveal that
the change made the model *worse* at the job it exists to do.

**Aggregate hit-rate change of more than −5 pp vs the previous
`backtest_report.md` on `main` should block the merge.** Manual triage
after that: the change is either (a) still worth it because it fixes a
different-mode failure, or (b) a regression that should be reverted or
tuned.

### Baseline

The current rules-only baseline (Layer A + Layer C, no LLM) hits
approximately **44%** on `historical_shocks_v1` (9 events). This is the
line Layer B (LLM reasoning) has to beat once wired up. The gap
represents the events that price momentum alone cannot detect — usually
policy-driven shocks where the leading indicator is a DGFT notice or a
border-quarantine headline, not a moving average crossing.

### Point-in-time discipline

`BacktestHarness` HARD-asserts (not soft-checks) that no fact whose
`fetch_date >= event_date` reaches the forecast callable. Combined with
`freezegun` locking `datetime.now()` to `event_date - lead_time_days`
inside the forecast call, this eliminates the two classic backtest bugs
(look-ahead leakage in fact inputs, and staleness-rule cheating via the
system clock).

Broom-grass (Amriso) events are intentionally NOT seeded — 
`aidlc-docs/inception/research/01-market-analysis.md` §3.5 documents
no verified single-shock events for broom grass over the past 10 years.
Adding synthetic shocks there would be hallucination, not evidence.
