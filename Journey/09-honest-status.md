# 09 — Honest Project Status

**Last updated:** 2026-07-13 (addendum below; original 2026-07-04 assessment retained underneath)

---

## 2026-07-13 addendum — LIVE DATA milestone

The single change this file said would flip the system to "useful for
arbitrage" — live Spices Board data — is **done**, plus several items the
2026-07-04 assessment listed as unbuilt have since shipped (extraction,
reconciliation, Layer B, backtest harness, alerting, backend API, scheduler).

What changed on 2026-07-13:

- **Live Spices Board ingestion works.** The site had restructured
  (large cardamom moved to `daily-price-large.html`, long-format auction
  archive); the parser now handles both layouts. 10 facts/day flow live.
- **Full history backfilled: 4,089 real auction records (Nov 2015 → Jul 2026)**
  via the paginated archive (`scripts/backfill_spices_board.py`,
  `make backfill`). Synthetic seed data is no longer needed for cardamom.
- **Kalimati switched to the official kalimatimarket.gov.np page** (Tier-1,
  Devanagari-numeral parser); the dead community wrapper is now a fallback.
- **Cross-market momentum bug fixed** in Layer A + Layer C: pooled
  multi-market series were producing phantom directional calls (latest row's
  market vs cross-market average). Momentum is now computed per market and
  aggregated (median deviation / majority vote). Backtest hit-rate unchanged
  (44.44%, 0 false positives).
- **Event calendar actually seeds** (23 events) — `seed_events()` existed but
  was never called by `init_db`.
- 300 tests passing. Dashboard/backend/alerting all smoke-tested green.

Still requiring operator action (see `himalayan-arb/SETUP.md`):
`ANTHROPIC_API_KEY` (unlocks LLM extraction + Layer B),
`AGMARKNET_API_KEY` (unlocks ginger data), AWS SSO (cloud deploy).

---

> **One-line answer to "is it done?" (2026-07-04):** No. MVP-Zero (~15% of the full system) is done. The other ~85% is not yet built.

---

## The 15% that IS done

| # | Component | Where it lives | State |
|---|---|---|---|
| 1 | Inception phase design docs | `aidlc-docs/` (~735 KB, 13 files) | ✅ Complete |
| 2 | Journey narrative | `Journey/` (9 files, ~80 KB) | ✅ Complete |
| 3 | Repo bootstrap + dynamic config | `himalayan-arb/shared/config.py` + Docker/Make/pyproject | ✅ Complete, no hardcoded values |
| 4 | Postgres/SQLite schema + migrations | `himalayan-arb/shared/models.py` + `migrations/` | ✅ 6 tables, Alembic init migration, 100% enum coverage |
| 5 | Spices Board scraper + parser | `himalayan-arb/ingestion/spices_board.py` | ✅ Fetches + parses (fixture only at MVP-Zero) |
| 6 | Rules-based forecast engine (Layer A + Layer C) | `himalayan-arb/forecast/` | ✅ Produces directional signals with evidence chain + confidence |
| 7 | Streamlit dashboard skeleton | `himalayan-arb/dashboard/app.py` | ✅ 3 tabs: forecasts, price history, raw facts |
| 8 | Test suite | `himalayan-arb/tests/` | ✅ 98 tests passing in 6.5s |
| 9 | End-to-end demo | `scripts/init_db → run_ingestion_from_fixture → seed_synthetic_history → run_forecast` | ✅ Runs in ~4s, produces 4 forecast rows |

**Reproducible right now:**
```bash
cd /home/ec2-user/environment/himalayan-arb
source .venv/bin/activate && pytest tests/ -q   # 98 passed
```

---

## The 85% that IS NOT done

Grouped by unit (see `aidlc-docs/inception/units-generation/units.md` for full spec of each).

### Data ingestion — not yet real
- [ ] **Live Spices Board fetch on schedule** — the fetcher exists, but it's currently pointed at a fixture. Flip a flag + add EventBridge cron and you have real cardamom Siliguri/Singtam/Gangtok data flowing every 24h. **Effort: hours.** No new credentials.
- [ ] **Agmarknet ginger data** (U3 expansion) — best ginger source. **Requires D-12: free API key from data.gov.in.** Effort: 1 sprint.
- [ ] **Kathmandu Post RSS + article ingestion** — Nepali news signal. Effort: 1 sprint.
- [ ] **Nepal Customs quarterly reports** — lagged confirmation. Effort: 1 sprint (PDF parsing).
- [ ] **DGFT restricted-item list monitoring** — quarantine/policy shock detection. Effort: 1 sprint.
- [ ] **Kalimati wholesale prices** via `github.com/adityathebe/kalimati-rate` — Kathmandu ginger demand proxy. Effort: 1 sprint.

### Extraction — currently regex only, not LLM
- [ ] **U4 LLM Extraction Agent** — Claude Sonnet 4.6 via LangGraph. Handles article text, disambiguates Amomum-vs-Elettaria, extracts qualitative claims when numbers are missing. **Requires D-13: Anthropic API key.** Effort: 1-2 sprints.
- [ ] **Nepali-language extraction eval set** — hand-labeled 50 snippets to catch quality drift. Effort: half sprint.

### Reconciliation — not yet exists
- [ ] **U5 Reconciliation Agent** — detects conflicting facts (same commodity/grade/timeframe with materially different values), writes conflict rows with reasoning, never silently picks winners. Effort: 1 sprint.
- [ ] **Conflicts inbox UI** in dashboard. Effort: half sprint.

### Forecasting — Layer B still missing
- [ ] **U6 Layer B: LLM reasoning agent** — reads reconciled facts + event calendar + rule outputs, produces reasoned directional call with cited evidence. Layer A rules already work; Layer B slots into `forecast/engine.py` at a known integration point. **Requires D-13: Anthropic key.** Effort: 1-2 sprints.
- [ ] **Ginger forecasting** (fresh + dried) — schema supports it; just need ingestion + rules calibrated. Effort: half sprint after ginger data flows.
- [ ] **Amriso monthly outlook** — needs monthly cadence + fewer signals; explicitly no daily/weekly per Decision 3. Effort: 1 sprint.

### Event Calendar — schema only
- [ ] **U6a Event Calendar seed content** — harvest windows, Indian festivals (Dashain, Tihar, Eid), Indian wedding season, known DGFT events. Table exists (`event_calendar` in schema); no rows seeded. Effort: half sprint (mostly data entry).
- [ ] **Event Calendar editor UI** — dashboard tab to add/edit ad-hoc events. Effort: half sprint.
- [ ] **Forecasting agent consumption** — Layer B reads calendar as structural input. Effort: half sprint (part of U6 Layer B).

### Backtest — the validation gate
- [ ] **U7 Backtest Harness** — point-in-time replay of the full forecasting agent against the 8-12 known historical shocks (2016-17 ginger collapse, 2020-21 border crisis, 2018 cardamom trough, 2025 cardamom surge, etc.). Emits directional hit-rate, false-positive rate, lead-time metrics. **This is the gate before deploying real capital.** Effort: 1 sprint.
- [ ] **Historical shock scenario data** — compiled from `aidlc-docs/inception/research/01-market-analysis.md`. Effort: half sprint (data collection).

### Human Review Gate — data only, no UI action
- [ ] **Review action endpoint** (`POST /forecasts/{id}/review`) — data field `human_reviewed` exists in schema but there's no way to flip it from the dashboard yet. Effort: quarter sprint.
- [ ] **"Actionable" filter** on dashboard — show only reviewed forecasts. Effort: quarter sprint.

### Alerting & Ops — not yet exists
- [ ] **U9 Staleness alerts** — email/Telegram when key Tier-1 signals are older than threshold. Effort: half sprint.
- [ ] **Ingestion failure alerts** — same channel. Effort: quarter sprint.
- [ ] **High-confidence forecast alerts** — ping user when a new forecast crosses confidence threshold. Effort: quarter sprint.
- [ ] **LLM cost dashboard + kill-switch** — critical once U4/U6 Layer B are live. Effort: half sprint.

### Cloud deployment — SQLite local only
- [ ] **U1 AWS CDK stack** — VPC, RDS Postgres, S3 (raw HTML snapshots), ECR, Fargate cluster, EventBridge cron, Secrets Manager. Fully-dynamic config (per D-14) already in shared/config.py, so this is CDK synthesis, not code refactoring. Effort: 1-2 sprints.
- [ ] **CI/CD pipeline** — GitHub Actions: lint → test → build → push ECR → CDK deploy. Effort: half sprint.
- [ ] **SQLite → Postgres migration path** — SQLAlchemy models already compatible; just Alembic upgrade against RDS. Effort: quarter sprint after U1.
- [ ] **Langfuse for LLM observability** — cloud or self-hosted. Effort: quarter sprint.

### Explicitly out of scope for MVP (documented deferrals)
- ❌ Automated trading — permanent design guardrail (per Decision 1 and Requirements §12)
- ❌ Mobile app
- ❌ Multi-user auth / trading-desk features
- ❌ Twitter/X real-time signal ingestion
- ❌ Facebook page scraping
- ❌ WhatsApp trader group monitoring (not scrapeable; documented gap)

---

## Total effort remaining

Rough estimate (in sprints — a sprint here ≈ one focused Kiro session):

| Bucket | Sprints |
|---|---|
| Live data + ingestion expansion (items 1-6) | 3-5 |
| LLM extraction + reasoning (U4, U6 Layer B) | 2-3 |
| Reconciliation (U5) + conflict UI | 1-2 |
| Event calendar seeding + wiring | 1 |
| Backtest harness (U7) | 1 |
| Human review gate UI | 1 |
| Alerting (U9) | 1 |
| AWS deploy (U1) + CI/CD | 2 |
| Hardening + Build & Test | 1 |
| **Total** | **~13-17 sprints** |

At one sprint per Kiro session, that's roughly a dozen more focused work sessions to reach a production-hardened v1.

---

## Can you make money with MVP-Zero as it stands right now?

**No.** The current forecast output is powered by synthetic seeded historical data (60 days of noise on a slight upward trend, `random_seed=42`, `source_tier=5`). The forecast direction is real; the data feeding it is not.

**The single change that flips this to "useful for arbitrage":** turn on the live Spices Board fetch (item 1 in "Not done" above). That's effort measured in hours, not sprints. After that you'd have real daily cardamom prices from the actual Indian markets Nepali product transits through, running through the same rules engine, producing real directional calls per grade.

**Before deploying real capital**, ideally add:
- Item 4 (LLM extraction) so we catch policy events reported in prose, not tables
- The backtest harness (U7) so we know what hit-rate the current rules actually achieve on known past shocks

---

## What you should do next

1. **Read this file** and `Journey/08-mvp-zero-milestone.md`
2. **Actually run the demo** (`cd himalayan-arb && source .venv/bin/activate && make demo` after installing missing pieces of Makefile, or the manual script sequence in file 08)
3. **Look at the Streamlit dashboard** (`streamlit run dashboard/app.py`)
4. **Then choose** one of these next actions:
   - **"live-fetch"** — I turn on real Spices Board ingestion. Real cardamom data flowing in this session.
   - **"go all-in"** — I dispatch a full parallel swarm to build ~all remaining units in one aggressive session
   - **"backtest-first"** — I build U7 before adding more data so we know what the rules-only signal is worth
   - **"specific unit X"** — I build a specific unit you name
   - **"pause"** — I stop here so you can review

---

*Related files:*
- `Journey/06-decision-log.md` D-16 (MVP-Zero shipped) and D-17 (next iteration pending)
- `Journey/08-mvp-zero-milestone.md` (full MVP-Zero details)
- `himalayan-arb/DEMO_OUTPUT.md` (reproducible demo report)
- `aidlc-docs/inception/units-generation/units.md` (full spec of every unit)
