# 02 — Inception Phase Summary

Inception is the AI-DLC phase where we decide **what to build and why**, before writing any code. It ran across two parallel waves of subagent research, totalling ~735 KB of documentation.

## Wave 1: Deep Research (4 parallel tracks)

Four specialist subagents worked simultaneously, each doing real web research and writing to a dedicated file.

### Track 1 — Market & Commodity Research
**Output:** `aidlc-docs/inception/research/01-market-analysis.md` (58 KB)

Key findings:
- **Nepal is a price-taker to India.** 90–99% of production exported to India; Indian traders/mandis effectively set the price. The best leading indicators are on the *Indian* side (Agmarknet, Spices Board Siliguri), not Nepali side.
- **Informal trade is a huge blind spot.** Broom grass: ~180,000 tons produced but only ~14,000 tons in Nepal customs records. Formal export data understates reality by up to 10x. The system must surface this uncertainty, not paper over it.
- **Historical shocks are identifiable and repeatable-patterned.** Ginger: 2016-17 collapse (Rs 170→Rs 10-15/kg due to Indian import surge), 2020-21 border-restriction crash. Cardamom: 2025 export surge. These become the backtest gold standard.
- **Grade complexity was under-specified in your rough spec.** Verified from FLCEN December 2025 quotes: Nepal-side grades are actually **Bold / Jumbo Jet / Ordinary** — the "SD" (Super Deluxe) in your original spec doesn't appear in any primary source. Also caught a species-confusion: "AGEB / super-bold" are Kerala green cardamom (*Elettaria*) grades, not Nepal's large/black (*Amomum*). System must disambiguate.
- **Top 5 price drivers ranked:** (1) India-side mandi arrivals & Spices Board daily prices, (2) border/quarantine status, (3) India DGFT policy changes, (4) harvest calendar + Indian festival demand cycles, (5) weather/monsoon anomalies affecting next-season supply.

### Track 2 — Data Source & API Feasibility
**Output:** `aidlc-docs/inception/research/02-data-sources.md` (31 KB)

Actual hands-on verification of every source in your registry. Key results:

| Source | Status | Verdict |
|---|---|---|
| Spices Board India daily price (indianspices.com) | Live, HTML scraping | **Adopt primary — best cardamom feed** |
| Agmarknet via data.gov.in API | Live, requires free API key | **Adopt primary — best ginger feed** |
| Kathmandu Post RSS | Live, RSS clean | **Adopt primary — best Nepali news** |
| `github.com/adityathebe/kalimati-rate` | Repo maintained, MIT licensed | **Adopt — saves us from building our own Kalimati scraper** |
| Nepal Customs (customs.gov.np) | Only downloadable reports, monthly lag | **Adopt secondary — for lagged confirmation** |
| Facebook/Twitter API for trader signals | Heavily paid/rate-limited in 2026 | **Defer post-MVP** |
| WhatsApp trader groups (biggest info source) | Not scrapeable at all | **Not accessible; documented as gap** |
| FLCEN direct feed | No API; quotes come via news | **Extract from press mentions only** |

**Gap flagged:** Agmarknet's West Bengal + Bihar ginger mandi coverage (Siliguri, Jogbani, Forbesganj — the border-adjacent ones) was not fully verified. Assam Hojai is confirmed and works as a proxy, but a one-hour spike is needed to confirm the closer mandis. This is one of 6 research gaps flagged for a second pass; it will be addressed during U3 (Ingestion) implementation.

### Track 3 — Agentic Architecture & Tech Stack
**Output:** `aidlc-docs/inception/research/03-architecture.md` (46 KB)

Locked stack:
- **Orchestration:** LangGraph 0.6.11, self-hosted on a single Fargate task at MVP. AgentCore (AWS managed) deferred to Month 3+.
- **LLM:** Claude Sonnet 4.6 via Anthropic direct API (not Bedrock) — prompt caching maturity, faster feature parity. Bedrock kept as env-var-swap fallback.
- **Data:** Postgres 16 on RDS (Single-AZ MVP, Multi-AZ post-MVP), pgvector for article embeddings, S3 for raw HTML/PDF snapshots.
- **Scheduling:** EventBridge cron.
- **Web fetch:** httpx + Tavily API for search fallback + Playwright for JS-rendered pages (rarely needed).
- **Dashboard:** Next.js 15 (not Streamlit — better UX for the drill-down views).
- **Observability:** Langfuse for LLM traces, CloudWatch for infra, structured JSON logs with correlation IDs.
- **CI/CD:** GitHub Actions → CDK deploy.

**MVP cost estimate:** under $200/month. Production-hardened: under $600/month.

### Track 4 — Forecasting Methodology
**Output:** `aidlc-docs/inception/research/04-forecasting-methodology.md` (47 KB)

The hard question — what forecasting logic actually works when data is sparse and noisy?

**Recommendation: 3-layer hybrid model**

- **Layer A — Rule-based structural model.** Encodes known relationships (e.g. "DGFT quarantine restriction on Nepali ginger → 20-40% price crash within 2-4 weeks"). Deterministic, auditable, always runs first.
- **Layer B — LLM reasoning agent.** Consumes recent fact-store + event calendar + Layer A output, applies qualitative judgment, outputs direction + evidence chain.
- **Layer C — Time-series baseline (naive + seasonal naive).** Sanity check. If Layer A and Layer B agree with each other and disagree with C by a lot, we flag caution.

Explicit conflict flag when layers disagree.

**Publish horizons:** 1-week and 2-week only. Skip daily (too noisy). Skip 3-month (narrative outlook only, not a directional call). Amriso only monthly.

**Realistic accuracy expectation table:**

| Commodity | 1-week | 2-week |
|---|---|---|
| Cardamom (Bold, Jumbo Jet) | 60–68% | 58–65% |
| Cardamom (Ordinary) | 55–62% | 55–60% |
| Ginger (fresh) | 60–70% | 58–65% |
| Ginger (dried) | 55–62% | 55–60% |
| Broom Grass (Amriso) | not published | monthly outlook: 55–60% |

This is what section 1 in file `01-project-genesis.md` is grounded in.

## Wave 2: Design Documents (4 stages, 2 parallel + 2 sequential)

Fed by the Wave 1 research, another set of subagents produced the formal design docs.

### Stage 5 — Requirements Document
**Output:** `aidlc-docs/inception/requirements/requirements.md` (70 KB, 807 lines)

- 83 Functional Requirements, atomic and testable
- 28 Non-Functional Requirements (performance, cost, availability, rate-limits, security, observability, maintainability)
- Refined data model: `price_facts`, `conflicts`, `forecasts`, `event_calendar`, `sources_registry`, `ingestion_runs`, `llm_calls`, `backtest_runs`, `grade_taxonomy`
- Traceability matrix mapping every FR to the research doc that justifies it
- **Contradiction Notes section** explicitly listing 8 places where research tracks disagreed or where I corrected your original spec

### Stage 6 — User Stories & Personas
**Output:** `aidlc-docs/inception/user-stories/personas.md` (26 KB) + `user-stories.md` (57 KB)

Personas:
- **Rajesh** — solo arbitrage trader (that's you). Uses the dashboard 2-3× per day, needs decisive views: what's the forecast, how confident, what's the evidence, is it fresh.
- **Priya** — analyst/reviewer (same person as Rajesh but different mental mode — reviewing facts, resolving conflicts, updating event calendar).
- **Admin** — ops operator (again, same person — LLM cost monitoring, source registry management, ingestion failure triage).
- **Fatima (future, not MVP)** — institutional buyer / trading-desk user; system designed toward this without building it.

10 epics, ~65 stories total, ~25 stories marked MVP-Must, rest deferred.

### Stage 7 — Workflow Planning
**Output:** `aidlc-docs/inception/plans/workflow-plan.md` (51 KB)

8-sprint plan (weeks 1–8) mapping units to sprints with acceptance gates. The original 4-week timeline in your spec was aggressive; the workflow plan documents why 8 weeks is honest.

### Stage 8 — Application Design
**Output:** `aidlc-docs/inception/application-design/application-design.md` (156 KB)

Component-by-component design covering all 9 units, agent prompt contracts (with explicit guardrails like Amomum-vs-Elettaria disambiguation), API surface (13 FastAPI endpoints), 5 sequence diagrams, event calendar design with seed content, backtest harness point-in-time architecture, and a rejected-options section.

### Stage 9 — Units Generation
**Output:** `aidlc-docs/inception/units-generation/units.md` (177 KB, 2229 lines)

The definitive buildable unit list:

| Unit | Name | Effort | Depends on |
|---|---|---|---|
| U1 | Infra Foundation (CDK, VPC, RDS, S3, ECR, Fargate, Secrets, EventBridge) | M | — |
| U2 | Core Schema & Migrations (Alembic, seed data, grade taxonomy) | S | — |
| U3 | Ingestion Agent (Spices Board, Agmarknet, Kalimati, Kathmandu Post RSS) | L | U1, U2 |
| U4 | Extraction Agent (LangGraph node, Sonnet 4.6, disambiguation, grade normalization) | M | U2, U3 |
| U5 | Reconciliation Agent (conflict detection, reasoning) | M | U4 |
| U6 | Forecasting Agent (Layer A rules + Layer B LLM + Layer C baseline) | L | U2, U4, U5 |
| U7 | Backtest Harness (point-in-time replay, scoring, report) | M | U6 |
| U8 | Dashboard & API (FastAPI + Next.js, key views, simple auth) | L | U2, U6 |
| U9 | Alerting & Ops (CloudWatch, Langfuse, kill-switch, cost dashboards) | S | U1, all others |

**Traceability:** 83/83 FRs and 28/28 NFRs covered. Zero gaps.

## The five decisions that shaped everything

These are the biggest architecture/scope choices that everything else follows from. Detailed rationale in `03-key-decisions.md`.

1. **Realistic accuracy target: 58–68% directional, not 95%**
2. **Grade taxonomy: Bold / Jumbo Jet / Ordinary (dropping "SD" which doesn't exist in primary sources)**
3. **Publish 1-week and 2-week only; Amriso monthly-only**
4. **LangGraph self-hosted on Fargate (not Bedrock AgentCore) at MVP**
5. **Anthropic direct API (not Bedrock) with Bedrock as fallback**

You implicitly approved all 5 by saying "continue with your work" after I flagged them. If you want to revisit any, tell me in the decision log and we'll re-open.

---

*Next: `03-key-decisions.md` — full rationale on each decision, with what was rejected and why.*
