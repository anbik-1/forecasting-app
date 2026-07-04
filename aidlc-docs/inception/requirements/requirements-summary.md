# Requirements Summary — Nepal Cash-Crop Price Forecasting Agent System (himalayan-arb)

**For quick executive review. Full document: `requirements.md`.**
**Date:** 2026-07-03 · **Status:** Awaiting approval before Application Design.

---

## What we are building

A single-operator agentic system that continuously watches ~15 public Nepal- and India-side data sources (Spices Board India daily auctions, Agmarknet mandi prices, Kalimati wholesale, NRB forex, Nepal Customs, DGFT notifications, Kathmandu Post + Nepali Times + HimalPress news), extracts structured price and event facts using LLM tool-calls, reconciles conflicts, and publishes **directional forecasts** (UP / FLAT / DOWN + magnitude band SLIGHT / MODERATE / SHARP / CRISIS + confidence 0–1) for **Large Cardamom (Alaichi), Ginger (Aduwa), and Broom Grass (Amriso)** on **1-week and 2-week horizons only**. Broom Grass gets monthly seasonal outlooks only — no source has daily/weekly Amriso prices. Every forecast carries a mandatory 3+ fact-store IDs as evidence, and high-confidence forecasts require human approval before publication.

## Honest accuracy expectations

**58–68% directional hit-rate on 1-week horizons** for anchor grades (Cardamom Bold, Ginger Dried A), versus a 45–55% seasonal-naive baseline; **65–78% precision on event-conditional shock alerts** (border/quarantine actions, Ramadan lead-up, India production shortfalls). The user's aspirational ~95% target is explicitly rejected as literature-inconsistent — even USDA WASDE, the world's best-resourced ag forecaster, is not calibrated at 95% on liquid US commodities. **The system's real moat is evidence traceability, not a headline hit-rate number.**

## Primary user

One solo arbitrage trader who is also the analyst, curator, and admin at MVP. Uses the system to time Nepal → India cross-border buy/sell decisions and to receive 24-hour early warnings on India-side policy shocks (the 2016 ginger ban precedent: Rs 170/kg → Rs 10–15/kg, ~90% collapse).

## What's IN scope

- Three commodities only: Large Cardamom, Ginger, Broom Grass.
- Nepal-side price forecasting; India-side signals as exogenous features.
- Directional + magnitude-band + confidence outputs; no point-price predictions.
- 1-week and 2-week horizons for Cardamom + Ginger; monthly seasonal outlook only for Amriso.
- Grade-level forecasting via anchor-and-spread (Cardamom Bold as anchor; Jumbo Jet ≈ 0.93×Bold, Ordinary ≈ 0.87×Bold; Ginger Dried A anchor).
- Event Calendar as a first-class Postgres table with human curators, versioning, and RBAC.
- Backtest harness against 12 dated historical shock events (2016 ginger ban, 2020 COVID crash, 2024–25 Ramadan surge, 2025 record cardamom exports, etc.) with strict point-in-time discipline.
- Human review gate on all HIGH-confidence forecasts, all reconciliation conflicts on anchor grades, and all ad-hoc event calendar entries.
- Streamlit dashboard with 9 must-have views (forecast timeline, source drill-down, conflicts, staleness, grade view, backtest results, calendar editor, review queue, admin).
- Telegram alerts (staleness, ingestion failure, HIGH forecast published, INR/NPR peg deviation, DGFT notice, LLM cost overrun).

## What's OUT of scope (MVP)

Automated trading; mobile app; multi-user auth; commodities beyond the three; daily point-price forecasts; 3-month directional forecasts; Amriso weekly forecasts; Twitter/Facebook/WhatsApp ingestion; TimescaleDB/OpenSearch; Bedrock AgentCore; cross-region DR.

## Tech stack (locked)

**Compute:** Single AWS Fargate task (0.5 vCPU / 1 GB) hosting LangGraph 0.6.11 worker + FastAPI + Streamlit + Langfuse in one container. **Data:** RDS Postgres 16 db.t4g.micro with pgvector 0.8 and pg_partman 5. **LLM:** Claude Sonnet 4.6 (reasoning, reconciliation, forecasting) + Haiku 4.5 (ingestion/extraction/classification) via Anthropic direct API, with aggressive prompt caching. **Ingress:** Cloudflare Tunnel + Access for MVP auth. **Scheduling:** EventBridge Scheduler → SQS → Fargate. **IaC:** AWS CDK v2 Python. **CI/CD:** GitHub Actions with OIDC.

## Cost ceilings (contracted)

- **MVP: ≤ USD $200/month** total (AWS + LLM + third-party APIs). Realistic estimate at 15 forecasts/day + 200 ingestion runs/day with 60–70% cache-hit rate: **~$130–160/month**.
- **Production-hardened: ≤ USD $600/month** (Multi-AZ RDS, Langfuse Cloud, Playwright pool, alerting redundancy).
- Hard token-budget per forecast run: 40,000 tokens; run aborts and emits FLAT if hit.

## Top 5 risks (from research synthesis)

1. **Data source dies** (Spices Board changes URL; Kalimati rebuilds) — mitigated by raw S3 snapshots, weekly extraction eval on golden HTMLs, per-source ingestion-failure alerts.
2. **LLM cost blowout** from agent loops or forecast rerun bugs — mitigated by hard per-run token budgets, Langfuse cost-per-trace alerts, tiered model routing.
3. **Informal-trade blind-spot** — WhatsApp trader groups and unrecorded cross-border flow are structurally unreachable. Mitigated by explicit acknowledgment, an optional manual weekly-price form for a partner exporter, and confidence penalties on single-source news cascades.
4. **Regime change** — a historical rule stops applying after a policy shift. Mitigated by rules-with-versioning, monthly backtest re-runs, and automatic `regime_shift_suspected` flag.
5. **False confidence** — system publishes HIGH-confidence forecast that turns out wrong. Mitigated by geometric-mean confidence formula (freshness × corroboration × conflict-penalty × analogue-backtest × layer-agreement), mandatory adversarial second-pass, and human review gate at HIGH badge.

## Two user-spec corrections baked into requirements

1. **Cardamom grades:** User spec's "Jumbo Jet / SD / Ordinary" corrected to verified FLCEN 3-tier **"Bold / Jumbo Jet / Ordinary"**. "SD" is retained only as a watchlist unknown-grade token.
2. **Species confusion:** User spec's "AGEB / super-bold / 8mm / 7mm" grades are for Small Green Cardamom (*Elettaria cardamomum*, Kerala) — they do NOT apply to Nepali Large Cardamom (*Amomum subulatum*). The requirements enforce species disambiguation at extraction time (FR-EXT-2) with an anti-confusion unit test.

## Two market realities that reshape design

1. **Every documented ginger crash traces to India-side border action, not weather** (Jan 2016 Nepalgunj block, Jul 2017 halt, Oct 2017 GST whipsaw, Jun 2020 COVID halt). This makes DGFT notifications, Kakarvitta Plant Quarantine Office notices, and Panitanki border news **first-class event streams**, not aggregate weather signals.
2. **Cardamom price is a Ramadan-timed derivative of Pakistani biryani demand**, filtered through Indian re-exporter margins. The Islamic lunar calendar (with its ~11-day-per-year Gregorian backward shift) is modelled explicitly as a seasonal feature — a naive month-of-year seasonality would systematically miss the Ramadan surge.

## What "success" looks like at 90 days

- Ingestion pipeline hitting ≥ 95% uptime across the ~15 sources.
- Cardamom Bold 1-week forecast: 60–68% directional hit-rate on 90-day rolling window.
- Ginger Dried A 1-week forecast: 58–66% hit-rate.
- 12 historical backtest events replayed with ≥ 8 correct directional calls.
- Time-to-signal < 24 hours after triggering event on backtest.
- Monthly AWS+LLM invoice under $200.
- Operator can trace any forecast to 3+ dated evidence facts to raw S3 snapshots in one click.

## Decisions we need approval on

Documented separately in the response summary — top 5 decisions the user must confirm or override before Application Design proceeds.

---

*See `requirements.md` for the full 100+ requirement specification, data model, and traceability matrix.*
