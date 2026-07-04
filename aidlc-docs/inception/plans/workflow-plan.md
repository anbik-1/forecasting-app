# Workflow Plan — Nepal Cash-Crop Price Forecasting Agent System (`himalayan-arb`)

**Version:** 1.0 (for approval)
**Date:** 2026-07-04
**Author:** Delivery Manager (AI-DLC Inception stage)
**Status:** Awaiting user approval before Application Design
**Input artifacts:**
- `aidlc-docs/inception/requirements/requirements.md` v1.0 (60+ FRs, 20+ NFRs, traceability matrix)
- `aidlc-docs/inception/research/03-architecture.md` (tech stack, MVP-vs-full split)
- `aidlc-docs/inception/research/04-forecasting-methodology.md` (functional milestones)
- User Stories (produced in parallel to this doc; expected at `aidlc-docs/inception/user-stories/stories.md`)

---

## 1. Executive Summary

**Project.** `himalayan-arb` is a single-operator agentic price-forecasting system for three Nepal cash crops — Large Cardamom (*Amomum subulatum*), Ginger (*Zingiber officinale*), and Broom Grass / Amriso (*Thysanolaena maxima*) — sold overwhelmingly (>98%) into a single buyer market (India). It ingests price / trade / policy / news signals from a curated Source Registry, extracts structured facts via LLM tool-calls, reconciles conflicts, and publishes evidence-linked directional forecasts on 1-week and 2-week horizons for cardamom and ginger, plus monthly seasonal outlooks for Amriso. Every forecast carries a mandatory evidence chain of ≥3 dated fact-store IDs; a human review gate operates on all HIGH-confidence forecasts. **Realistic accuracy target: 58–68% directional hit-rate on 1w+2w horizons (per Requirements §10 and Research 04-§10.2) — not the aspirational "95%" from the initial user spec, which is literature-inconsistent.**

**MVP scope (locked).** 3 commodities × the following grades: cardamom Bold (anchor) / Jumbo Jet / Ordinary; ginger Fresh / Dried A (anchor); amriso ungraded seasonal only. Dashboard = Next.js 15 + FastAPI backend. Orchestration = LangGraph 0.6.11 self-hosted on Fargate. LLM = Anthropic direct API (Sonnet 4.6 for reasoning, Haiku 4.5 for extraction). Data plane = Postgres 16 on RDS with `pgvector` + `pg_partman`. Infra = AWS CDK v2 Python. Region = `us-east-1`. Cost ceiling = ≤ USD $200/month all-in at MVP (NFR-COST-1).

**Timeline commitment: 8 calendar weeks to MVP Definition of Done (§6), delivered by a single part-time operator.** This is an explicit and honest revision of the original user-spec "~4-week MVP" target. Reasoning:
1. Research 03-§12 admits Week 4 is a "harden" week that assumes Weeks 1–3 already produced ~30 sources and CDK-deployed multi-service infra with human-in-the-loop — an unrealistic burn rate for a solo operator working part-time.
2. Requirements has 60+ FRs across 11 functional areas plus 20+ NFRs. Even at 1 FR/hour of implementation-plus-test, that is ~80–100 focused hours before hardening — 4 weeks part-time cannot absorb this.
3. Forecast quality depends on a working backtest harness (FR-BT-1 replays 12 historical shock events); backtest cannot begin until ingestion, extraction, fact-store, and forecasting layers all exist. That is a hard dependency chain of ~5 units, each needing 4–8 person-days.
4. The single-operator constraint (NFR-MAINT-1) forbids parallelising by adding humans. The plan trades time for risk.
5. Weeks 7–8 are explicit "harden + ginger/amriso source expansion + backtest tuning + buffer" — not padding but the space in which the difference between "code runs" and "operator trusts the output" is realized.

**Deviation from user-original 4-week spec is called out in §8 (Risks) and in the follow-up summary below the plan.**

---

## 2. Phase & Stage Selection (AI-DLC)

### 🔵 INCEPTION PHASE

| Stage | Decision | Rationale |
|---|---|---|
| Workspace Detection | **DONE** | Greenfield confirmed; no prior `aidlc-state.md` or codebase; state initialized. |
| Reverse Engineering | **SKIP** | Greenfield project; no existing code to analyze. |
| Requirements Analysis | **DONE** | Comprehensive `requirements.md` v1.0 exists (60+ FRs, 20+ NFRs, traceability matrix, dependency register, risk register). |
| User Stories | **DONE (parallel)** | Executing in parallel to this doc per user's overall task; stories will reference the personas already defined in Requirements §3 (Operator / Analyst / Admin). |
| Workflow Planning | **THIS DOC (EXECUTE)** | Required by AI-DLC core workflow (always executes). Produces sprint plan, unit decomposition, parallelizability, definition of done. |
| Application Design | **EXECUTE** | New system with 9 novel components (Ingestion Agent, Extraction Agent, Reconciliation Agent, Forecasting Agent, Fact Store, Event Calendar, Backtest Harness, Dashboard/API, Alerting/Ops). Complex inter-agent contracts (LangGraph state, forecast JSON contract per FR-FCST-1, evidence chain per FR-FCST-4). Locked-stack decisions need component-level design (Sonnet vs Haiku assignments, Postgres schema shape, LangGraph node boundaries). |
| Units Generation | **EXECUTE** | System decomposes cleanly into 9 buildable units with distinct owners, dependencies, and acceptance gates (previewed in §3 below). Solo operator needs the units enumerated to control WIP and sequence deliveries. |

### 🟢 CONSTRUCTION PHASE (per-unit loop)

The per-unit sub-stages differ by unit. The matrix below states EXECUTE / SKIP per unit per sub-stage. Full unit definitions in §3.

| Unit | Functional Design | NFR Requirements | NFR Design | Infrastructure Design | Code Generation |
|---|---|---|---|---|---|
| **U1: Infra Foundation** | SKIP (no business logic — CDK constructs only) | **EXECUTE** (cost ceiling NFR-COST-1, security NFR-SEC-*, availability NFR-AVAIL-1) | **EXECUTE** (NFR patterns: private subnet, Secrets Manager, no NAT gw, OIDC deploy) | **EXECUTE** (this IS an infra unit) | **EXECUTE** (CDK Python code) |
| **U2: Core Schema & Migrations** | **EXECUTE** (grade taxonomy rules FR-EXT-6, immutability FR-FS-2, partitioning strategy, PIT queries FR-FS-4) | **EXECUTE** (retention NFR-FS-3, security NFR-SEC-2 PII scan, perf on point-in-time queries) | **EXECUTE** (index strategy, partition strategy, pgvector HNSW config) | **EXECUTE** (RDS parameter group, Alembic pipeline, seed job) | **EXECUTE** (Alembic migrations + seed scripts) |
| **U3: Ingestion Agent** | **EXECUTE** (per-source adapter contracts, rate-limit rules FR-ING-13, denylist FR-ING-15, snapshot rules FR-ING-12) | **EXECUTE** (NFR-RATE-*, NFR-PERF-3 ingestion duration, NFR-OBS-3 run logging) | **EXECUTE** (`aiolimiter` token buckets, Playwright pool, DLQ + retry patterns, robots.txt enforcement) | **EXECUTE** (EventBridge → SQS wiring, DLQ, S3 bucket lifecycle) | **EXECUTE** (source adapters + LangGraph nodes) |
| **U4: Extraction Agent** | **EXECUTE** (structured-output schema FR-EXT-1, disambiguation guardrails FR-EXT-2, cascade detection FR-EXT-5, grade normalization FR-EXT-6, event-type classification FR-EXT-3) | **EXECUTE** (Haiku cost per FR-EXT-7, NFR-COST-3 token budget, NFR-OBS-1 Langfuse) | **EXECUTE** (tool-calling JSON schema pattern, prompt caching, Nepali-language handling) | **EXECUTE** (Langfuse routing, LLM call log persistence) | **EXECUTE** (extraction LangGraph node + tool defs) |
| **U5: Reconciliation Agent** | **EXECUTE** (conflict-detection rules FR-REC-1 >15% divergence, resolution actions FR-REC-2, anchor-grade human gate FR-REC-3, cascade cap FR-REC-4) | **EXECUTE** (Sonnet cost, review-queue latency NFR-PERF, alerting NFR-OBS-4) | **EXECUTE** (Sonnet prompt design, review-queue workflow states) | **EXECUTE** (scheduled job trigger, review-queue notification wiring) | **EXECUTE** (reconciler LangGraph node + human-review interrupt) |
| **U6: Forecasting Agent** | **EXECUTE** (4-layer hybrid FR-FCST-5, confidence formula FR-FCST-7, staleness gate FR-FCST-9, grade anchor-spread FR-FCST-10, adversarial pass FR-FCST-12, defer-to-baseline FR-FCST-6) | **EXECUTE** (NFR-COST-3 token budget per forecast, NFR-PERF-1 24h time-to-signal, NFR-OBS-2 audit trail) | **EXECUTE** (LangGraph state design, prompt caching strategy, anti-confusion prompt FR-FCST-11) | **EXECUTE** (scheduling of forecast runs, review-queue integration) | **EXECUTE** (Layer A rule engine + Layer B LLM node + Layer C baseline + Layer D reconciliation) |
| **U7: Backtest Harness** | **EXECUTE** (12-event replay FR-BT-1, point-in-time discipline FR-BT-2, rule pinning FR-BT-3, metrics FR-BT-4) | **EXECUTE** (CI regression threshold NFR/FR-BT-5, run duration bound) | **EXECUTE** (leakage-diff test design, immutable snapshot query pattern) | **EXECUTE** (backtest run scheduling, report S3 storage) | **EXECUTE** (harness + scoring + report generation) |
| **U8: Dashboard & API** | **EXECUTE** (view specs FR-DASH-2..9, FastAPI contracts, review-queue single-action UX FR-HRG-5) | **EXECUTE** (NFR-PERF-2 p95 3s load, NFR-SEC-3 auth, dashboard availability) | **EXECUTE** (Next.js 15 app-router structure, FastAPI schema, auth via Cognito/Cloudflare Access) | **EXECUTE** (ALB / Cloudflare Tunnel wiring, DNS, static hosting) | **EXECUTE** (Next.js + FastAPI code) |
| **U9: Alerting & Ops** | **EXECUTE** (alert taxonomy FR-ALERT-1..7, admin flows FR-ADMIN-1..5) | **EXECUTE** (NFR-OBS-4 CloudWatch metrics, cost dashboards, kill-switch) | **EXECUTE** (SNS + Telegram fallback pattern, cost-alert integration, Langfuse cost view) | **EXECUTE** (CloudWatch alarms, SNS topics, dashboards) | **EXECUTE** (alert dispatchers + admin views + runbooks) |

**Rationale summary:**
- Functional Design is skipped only for U1 (pure infra — no business logic in CDK constructs beyond what NFR/Infra Design covers).
- NFR Requirements + NFR Design + Infrastructure Design execute for every unit because cost (NFR-COST-1 = $200/mo), rate-limit politeness (NFR-RATE-*), and observability (NFR-OBS-*) are cross-cutting constraints that will bite in every unit.
- Code Generation is ALWAYS EXECUTE per AI-DLC spec.

### 🔨 BUILD & TEST — **EXECUTE (full)**

**Rationale:** Backtest harness (U7) is the acceptance gate for the entire system's trustworthiness (FR-BT-5 CI regression enforces this). Integration tests are non-optional because the system's value proposition — "traceable evidence, no black-box" — requires that the ingestion → extraction → reconciliation → forecast → dashboard chain works end-to-end. Perf tests are required for NFR-PERF-1/2/3. Security tests (Trivy container scan, SCA on dependencies) are required for NFR-SEC-*.

### 🟡 OPERATIONS — **PLACEHOLDER (per AI-DLC spec)**

Deployment planning, monitoring, incident response, and maintenance workflows are AI-DLC placeholder stages. In this project, operational readiness artifacts are surfaced inside the Construction phase (via U9 Alerting & Ops and Build & Test's ops runbook); the AI-DLC Operations phase itself remains a placeholder until AI-DLC releases the operations stage spec.

---

## 3. Unit Decomposition Preview

**Note:** Final numbering, dependency graph, and precise scope will be locked in the Units Generation stage. This section is the recommended set for user validation.

### U1: Infra Foundation

- **Purpose (2 lines):** Stand up all AWS baseline resources — VPC, subnets, RDS Postgres, S3, ECR, Fargate cluster, ALB, Secrets Manager, EventBridge Scheduler, SQS + DLQ, CloudWatch, Langfuse skeleton. Establish IaC + CI/CD conventions so subsequent units deploy on push.
- **Owns:** VPC + subnets (private, no NAT); RDS Postgres 16 db.t4g.micro Single-AZ; S3 buckets (`nepricer-raw-snapshots-*`); ECR repos; Fargate cluster + task definition template; Secrets Manager secret slots; EventBridge Scheduler; SQS main + DLQ; CloudWatch log groups; GitHub Actions OIDC role; CDK app skeleton.
- **Consumes:** External — AWS account, GitHub repo, Cloudflare account (for Tunnel). Internal — none.
- **Effort tier:** **M** (medium — 5–8 person-days including CDK v2 Python learning curve if operator is new to CDK; well-trodden path).
- **Key NFRs owned:** NFR-COST-1 (baseline fixed floor ~$50/mo), NFR-SEC-4 (private RDS), NFR-MAINT-2 (all IaC, no click-ops), NFR-MAINT-3 (OIDC deploys, no static keys).

### U2: Core Schema & Migrations

- **Purpose (2 lines):** Define and deploy Postgres schemas for the entire fact store, forecast store, and audit surfaces (per Requirements §6). Seed grade taxonomy, source registry, initial event calendar.
- **Owns:** Alembic migration chain; tables `price_facts` (partitioned via `pg_partman`), `event_facts`, `articles`, `conflicts`, `forecasts`, `event_calendar`, `sources_registry`, `ingestion_runs`, `llm_calls`, `backtest_runs`, `grade_taxonomy`, `human_review_actions`; pgvector extension + HNSW index setup; seed scripts (grade taxonomy per Requirements §6.4 initial rows; source registry per Requirements §7; recurring event calendar per FR-EC-2).
- **Consumes:** U1 (RDS instance, VPC ingress). External — none at build time.
- **Effort tier:** **M** (5–7 person-days; schema is spec'd in detail but partitioning + pgvector + pg_partman coordination has integration risk).
- **Key FRs owned:** FR-FS-1..5 (fact store), FR-EC-1..6 (event calendar), FR-EXT-6 (grade taxonomy source-of-truth), FR-FS-2 (immutability enforced by DB privileges).

### U3: Ingestion Agent

- **Purpose (2 lines):** Scheduled fetch layer for all data sources with per-domain rate-limit politeness, raw-content S3 persistence, and DLQ-backed retries. Ingest-only — no extraction — the raw HTML/PDF/JSON hits `articles` + S3, the LLM sees it in U4.
- **Owns:** Source adapters for Spices Board India (FR-ING-1/2), Agmarknet data.gov.in (FR-ING-3), Kalimati Market homepage (FR-ING-4), Kalimati Excel backfill (FR-ING-5), NRB Forex (FR-ING-6), Kathmandu Post/HimalPress/Nepali Times (FR-ING-7/11), Nepal DoC (FR-ING-8), MoALD (FR-ING-9), DGFT (FR-ING-10); LangGraph ingest node; `aiolimiter` token buckets per domain; `urllib.robotparser` gate (NFR-RATE-3); denylist enforcement (FR-ING-15); raw snapshot writer to S3 (FR-ING-12); `ingestion_runs` writer (NFR-OBS-3).
- **Consumes:** U1 (SQS, S3, Fargate, EventBridge, Secrets Manager for API keys), U2 (`sources_registry`, `ingestion_runs`, `articles`), external — 10+ upstream HTTP endpoints listed in Requirements §7.
- **Effort tier:** **L** (large — 10–14 person-days; each source has its own quirks — Kalimati homepage vs `/price` per Ref 02-§2.4, Spices Board pagination for 415 archive pages per FR-ING-2, data.gov.in API key registration per Requirements §9.3, Playwright for JS-rendered pages).
- **Sprint 2 sub-scope:** Cardamom-only Tier-1 (Spices Board + Kathmandu Post + DGFT + NRB) first; ginger and amriso sources deferred to Sprint 7.

### U4: Extraction Agent

- **Purpose (2 lines):** Convert raw ingested content into structured `price_facts` and `event_facts` via Claude Haiku 4.5 tool-calling with a JSON-schema-enforced output. Enforce Amomum-vs-Elettaria disambiguation (FR-EXT-2) at extraction time, not downstream.
- **Owns:** LangGraph extraction node; Pydantic v2 tool schemas for `price_fact`, `event_fact`; system prompt with anti-confusion clause (FR-EXT-2); Nepali → English handling in prompt; primary-source-id resolution (FR-EXT-5); confidence scoring hooks; unknown-grade review flagger (FR-EXT-6); `stale_price_suspected` flag (FR-EXT-4); `llm_calls` writer (NFR-OBS-1); prompt template versioning + prompt cache markers.
- **Consumes:** U1 (Fargate compute, Secrets for Anthropic key), U2 (`price_facts`, `event_facts`, `articles`, `grade_taxonomy`, `llm_calls`), U3 (raw content from `articles`); external — Anthropic API.
- **Effort tier:** **L** (10–12 person-days; extraction correctness is the single hardest quality gate — 50-snippet hand-labeled test set for ≥90% precision, Nepali edge cases, cascade detection).
- **Key FRs owned:** FR-EXT-1..7; FR-EC-3 (auto-drafts ad-hoc events from DGFT keyword hits).

### U5: Reconciliation Agent

- **Purpose (2 lines):** Nightly (or event-triggered) scan for `(commodity, grade, market, as_of_date)` tuples with >15% price divergence across multiple facts; write `conflicts` rows; propose AI resolution; route anchor-grade conflicts within 7-day forecast window to human review.
- **Owns:** LangGraph reconciler node using Sonnet 4.6; conflict-detection SQL; `conflicts` row writer; `ai_proposed_resolution` LLM prompt; cascade cap enforcement (FR-REC-4); human-review interrupt (FR-REC-3); review-queue notification.
- **Consumes:** U1 (Fargate, Anthropic), U2 (`price_facts`, `conflicts`, `sources_registry`), U4 (facts to reconcile).
- **Effort tier:** **M** (5–7 person-days).
- **Key FRs owned:** FR-REC-1..4, FR-HRG-4 (anchor-grade routing).

### U6: Forecasting Agent

- **Purpose (2 lines):** The publish layer. Produces JSON-contract forecasts (FR-FCST-1) at 1w/2w horizons for cardamom Bold/Jumbo Jet/Ordinary and ginger Fresh/Dried A, plus monthly seasonal outlooks for amriso. Implements the 4-layer hybrid (rules + LLM + baseline + reconciliation) with adversarial second-pass and mandatory ≥3 evidence-fact-IDs.
- **Owns:** Layer A rule engine (~25 rules per Ref 04-§3.1 initial rule set); Layer B Sonnet 4.6 reasoning node with anti-confusion prompt (FR-FCST-11); Layer C seasonal-naive baseline; Layer D reconciler (FR-FCST-6 defer-to-baseline); confidence formula (FR-FCST-7 geometric mean of five subscores); adversarial second-pass (FR-FCST-12); grade anchor-spread (FR-FCST-10); staleness gate (FR-FCST-9); freshness gate; token-budget kill-switch (NFR-COST-3); forecast writer to `forecasts`; human-review-gate router (FR-HRG-1/2).
- **Consumes:** U1 (compute, Anthropic), U2 (`price_facts`, `event_calendar`, `forecasts`, `grade_taxonomy`), U4 (fresh facts), U5 (conflict-flagged facts).
- **Effort tier:** **L** (10–14 person-days; the confidence formula, staleness gate, adversarial pass, and rule engine are all novel code with high correctness stakes).
- **Key FRs owned:** FR-FCST-1..12, FR-HRG-1/2 routing.
- **Milestone functional gates (per Ref 04-§10.2):** Sprint 4 delivers Layer A + Layer C; Sprint 4 end delivers Layer B; Sprint 5 the backtest determines whether the forecast layer is publish-ready.

### U7: Backtest Harness

- **Purpose (2 lines):** Point-in-time replay engine for the 12 historical shock events (Requirements §2.6) with strict `observed_at < D AND ingested_at < D` filtering (FR-BT-2). Enforce leakage-diff test; publish per-event report + aggregate metrics; wire CI regression job (FR-BT-5).
- **Owns:** Backtest harness scripts; leakage-diff automated test; rule-version pinner (FR-BT-3); metrics scorer (directional_hit, lead_time, magnitude_in_band, Brier, McNemar p-value); `backtest_runs` writer; report generator to S3; GitHub Actions CI job that fails on >5pp regression.
- **Consumes:** U2 (immutable fact ledger with `observed_at`/`ingested_at`), U6 (the forecast function under test), historical shock scenario data (loaded manually — 12 events with actual outcomes annotated).
- **Effort tier:** **L** (8–12 person-days; historical shock data curation is grinding manual work; leakage-diff test design is subtle).
- **Key FRs owned:** FR-BT-1..6.
- **Critical:** This is the acceptance gate before any forecast is trusted. Sprint 5 exists specifically to build this gate.

### U8: Dashboard & API

- **Purpose (2 lines):** Next.js 15 (app router) + FastAPI backend serving the 9 must-have views (FR-DASH-2..9): Forecast Timeline, Source Drill-Down, Conflicts Panel, Staleness Panel, Grade View, Backtest Results, Event Calendar Editor, Review Queue, and admin surfaces (Source Registry, LLM cost).
- **Owns:** FastAPI service exposing typed JSON endpoints for facts/forecasts/conflicts/events/backtest results; Next.js 15 app-router pages; auth (Cloudflare Access at MVP → Cognito at prod tier); review-queue single-action UX; drill-through from forecast → evidence facts → S3 raw snapshot.
- **Consumes:** U1 (Fargate, ALB, Cloudflare Tunnel), U2 (all read schemas), U6 (forecast writes triggering UI refresh), U5/U4/U3 (upstream data for views).
- **Effort tier:** **L** (10–14 person-days; Next.js 15 + FastAPI + auth stitching + 9 view screens is genuinely large).
- **Key FRs owned:** FR-DASH-1..10; FR-HRG-5 (review-queue UX); FR-ADMIN-1..5 (admin views).
- **Deviation flag (see summary):** Requirements v1.0 §5 Dashboard Recommendation was Streamlit; the user's overall task locks Next.js 15. This plan honors the user's explicit lock and flags this as a divergence from the requirements doc — this needs to be reconciled by amending Requirements or accepting the divergence explicitly.

### U9: Alerting & Ops

- **Purpose (2 lines):** Operational surface — CloudWatch alarms → SNS → Telegram + email; kill-switch; LLM-cost dashboard; DGFT-notice alerts; staleness / ingestion-failure / peg-deviation alerts; ops runbook.
- **Owns:** Telegram bot integration; SNS topic + email subscription; CloudWatch alarms (LLM cost/day, ingestion success rate, DLQ depth, review-queue depth, forecast publish rate); Langfuse cost dashboard link; kill-switch mechanism (a config flag that halts scheduled runs); ops runbook (≤5 pages per NFR-MAINT-1); secrets rotation UI hook (FR-ADMIN-4).
- **Consumes:** U1 (SNS, CloudWatch, Secrets), U2 (`llm_calls`, `ingestion_runs`, `human_review_actions`), U8 (admin dashboard host).
- **Effort tier:** **M** (5–7 person-days).
- **Key FRs owned:** FR-ALERT-1..7, FR-ADMIN-3..5, NFR-OBS-4.

---

## 4. Build Sequence (Sprint Plan)

**Sprint length:** 1 calendar week. **Total:** 8 sprints (~8 calendar weeks). **Operator model:** single part-time operator ~15–25 focused hours per week (per NFR-MAINT-1). Timeline assumes no Anthropic outage, no AWS us-east-1 incident, and no source-site regime change during build.

**Acceptance gates are concrete (not "code done") — every sprint ends with an evidence artifact that proves the sprint's value proposition.**

### Sprint 1 — U1 + U2 in parallel

**Deliverables:**
- U1: CDK app deployed to a fresh AWS account. `cdk deploy` produces VPC, RDS Postgres 16, S3 buckets, ECR, Fargate cluster (empty task def), Secrets Manager slots (empty), EventBridge Scheduler (no rules yet), SQS + DLQ, CloudWatch log groups, GitHub Actions OIDC role. Cost baseline recorded.
- U2: All Alembic migrations run against dev RDS. Seed data loaded: grade taxonomy (8 rows per Requirements §6.4), source registry (~15 rows per Requirements §7), event calendar (10+ recurring events per FR-EC-2). `pgvector` extension + HNSW index confirmed.

**Acceptance gate:**
- `cdk destroy` and `cdk deploy` on a fresh clone succeeds in ≤30 minutes (NFR-MAINT-2 acceptance test).
- SQL query `SELECT COUNT(*) FROM grade_taxonomy WHERE anchor=true;` returns exactly 3 rows (cardamom Bold, ginger Dried A, amriso Ungraded).
- `SELECT COUNT(*) FROM event_calendar WHERE status='active';` returns ≥10 (FR-EC-2 acceptance).
- Point-in-time query stub returns empty result set with `observed_at < NOW() AND ingested_at < NOW()` filter (verifies FR-FS-4 index is in place).
- First AWS bill snapshot ≤ $5 for the week (proves fixed floor is respected).

**Risks:**
- CDK v2 Python learning curve if operator is new — mitigation: use the minimum CDK constructs and copy from AWS reference solutions.
- `pg_partman` on RDS requires specific parameter group — mitigation: test in Sprint 1, do not defer.

### Sprint 2 — U3 Ingestion (cardamom Tier-1 only)

**Deliverables:**
- Source adapters for Spices Board India daily large-cardamom auction (FR-ING-1), Kathmandu Post daily keyword-filtered scrape (FR-ING-7, cardamom keywords only), DGFT daily notification monitor (FR-ING-10), NRB Forex daily (FR-ING-6).
- Playwright chromium in the container image; `aiolimiter` per-domain rate limits verified via metrics.
- EventBridge Scheduler → SQS → Fargate long-poll worker running end-to-end.
- Raw HTML/PDF snapshots landing in S3 with content-hashed keys (FR-ING-12).
- `ingestion_runs` rows populated for every scheduled trigger.
- Spices Board 415-page archive backfill (FR-ING-2) partial or complete — target ≥ 3,000 rows.

**Acceptance gate:**
- 5 consecutive successful daily Spices Board runs (proves 24h < acceptance per FR-ING-1).
- `robots.txt` violation counter = 0 over 7-day observation (NFR-RATE acceptance).
- Fetch a specific `price_fact_id`'s raw source: retrieve the exact HTML bytes from S3 that produced the row (FR-ING-12 acceptance).
- Denylist test: attempt to fetch `agmarknet.gov.in` direct returns hard-blocked error (FR-ING-15).
- Ingestion-run p95 duration < 30 minutes (NFR-PERF-3).

**Risks:**
- **Highest sprint-2 risk: Kalimati homepage rendering changes** — mitigation: build against homepage HTML per Ref 02-§2.4 note; do NOT scrape `/price` which requires headless browser. If Kalimati fails, ginger side (deferred to Sprint 7) is impacted, not cardamom.
- Spices Board pagination flakiness — mitigation: exponential backoff + resumable state via `pg_partman` last-successful-page marker.
- data.gov.in API key registration (Requirements §9.3) — mitigation: apply for key in Sprint 1 (needs lead time).

### Sprint 3 — U4 Extraction + start U5 Reconciliation

**Deliverables:**
- U4: Extraction LangGraph node with Haiku 4.5 tool-calling; Pydantic v2 `price_fact` + `event_fact` schemas; anti-confusion prompt clause (FR-EXT-2); primary-source-id resolver (FR-EXT-5); grade normalization against `grade_taxonomy` (FR-EXT-6); `stale_price_suspected` flag (FR-EXT-4); Langfuse trace logging for every LLM call (NFR-OBS-1).
- U4: **Hand-labeled Nepali test set of 50 snippets** — this is the acceptance corpus, not a nice-to-have. Curation of the corpus happens in this sprint.
- U5 start: Conflict detection SQL against last 30 days of facts; `conflicts` row writer; NO human-review workflow yet (deferred to Sprint 4).

**Acceptance gate:**
- Extraction precision ≥ 85% on the 50-snippet hand-labeled test set (target ≥90% moves to Sprint 4 tuning).
- **Amomum-vs-Elettaria anti-confusion unit test passes** (FR-EXT-2 acceptance) — feed a Kochi small-cardamom article and assert it does not surface as evidence for Nepal cardamom.
- Cascade unit test passes (FR-EXT-5) — 5 articles quoting one FLCEN statement → corroboration count = 1.
- Cost per extraction call: p95 < $0.02 (proves NFR-COST-3 token budget is in reach).
- Langfuse dashboard shows 100% of extraction LLM calls with model / input_tokens / output_tokens / cost.
- ≥ 1 `conflicts` row generated in the last 7 days of ingested data (proves reconciliation detection is working).

**Risks:**
- **Extraction precision below 85%** on the 50-snippet test set means Sprint 4 has to burn cycles on prompt engineering rather than moving forward. Mitigation: start test-set curation in Sprint 2, not Sprint 3.
- Nepali-language edge cases (grade names in Devanagari) — mitigation: include ≥15 Nepali-script snippets in the test set.

### Sprint 4 — Complete U5 + U6 Layers A & B

**Deliverables:**
- U5 complete: Sonnet 4.6 reconciler proposing `ai_proposed_resolution` for every open conflict within 1 hour (FR-REC-2); anchor-grade human-review routing (FR-REC-3); cascade cap enforcement (FR-REC-4).
- U6 Layer A: Rule engine with initial 25 rules from Ref 04-§3.1 (harvest, festival, border, monsoon, disease, GST-whipsaw, Ramadan T−30 lunar-adjusted per FR-EC-6, Indian-production-shortfall, etc.); rule-versioning (`effective_at`, `superseded_at`).
- U6 Layer B: Sonnet 4.6 reasoning node with anti-confusion prompt (FR-FCST-11); evidence-array enforcement (FR-FCST-4 rejects <3 evidence); adversarial second-pass (FR-FCST-12).
- U6 Layer C: seasonal-naive directional baseline.
- U6 Layer D: reconciliation with defer-to-baseline (FR-FCST-6).
- Confidence formula (FR-FCST-7) unit-tested on synthetic inputs.
- Forecasts written to `forecasts` table with `review_status='pending_review'` (no auto-publish yet).

**Acceptance gate:**
- First live cardamom Bold 1-week and 2-week forecasts appear in `forecasts` table with ≥3 evidence-fact-IDs each (FR-FCST-4 acceptance).
- Adversarial-pass counter-argument stored in every forecast's audit trail with confidence ≥ 0.6.
- Freshness gate unit test: mocked stale Tier-1 signal → forecast emits FLAT with `suppressed_reason='tier1_stale'`.
- Reconciliation end-to-end: inject two conflicting cardamom Bold Birtamod prices → `conflicts` row appears → Sonnet writes `ai_proposed_resolution` within 1 hour → anchor-grade routes to `pending_human`.
- Cost per forecast run: p95 < $0.15 (well under $8/day threshold in FR-ALERT-7).

**Risks:**
- **Layer B LLM disagrees with Layer A rules more than expected** → high `conflict_flag=true` rate → most forecasts route to human review → operator gets swamped. Mitigation: measure disagreement rate on trailing 30 days of data mid-sprint; adjust rule priors if disagreement > 40%.
- Rule-version pinning subtleties (FR-BT-3 requires it for backtest in Sprint 5) — mitigation: get the `effective_at`/`superseded_at` schema right in Sprint 4, not retrofitted in Sprint 5.

### Sprint 5 — U7 Backtest Harness (the trust gate)

**Deliverables:**
- Historical shock scenario data curated for all 12 events (Requirements §2.6): dated prices before/after each event, actual direction and magnitude, sources annotated.
- Point-in-time replay engine strictly filtering `observed_at < D AND ingested_at < D` (FR-BT-2).
- Leakage-diff automated test (FR-BT-2 acceptance).
- Metrics scorer producing all 6 metrics per event (FR-BT-4): directional_hit, lead_time_days, false_positive_count, magnitude_in_band, Brier score, McNemar p-value.
- Report generator writing per-event markdown reports to S3 (FR-BT-6).
- `backtest_runs` table populated for the full 12-event run.
- CI regression job in GitHub Actions with the 5pp threshold (FR-BT-5).

**Acceptance gate — HARD GATE, this is the trust gate for the entire system:**
- **Aggregate directional hit-rate on the 12-event backtest ≥ 55%** (the low end of the 58–68% realistic target range; if below 55%, the forecasting layer is not trustworthy and must be tuned before Sprint 6 opens).
- **Leakage-diff test passes**: run event E9 (2023 India ginger shortfall) with and without the time-gate. Outputs must materially differ; if identical, the time-gate is broken and this sprint has failed.
- ≥ 6 of the 12 events called correctly on direction at 1w or 2w horizon.
- Every backtest_run has a full evidence chain (fact IDs) that resolves via the fact store as of `event_date - 1 day`.

**Risks:**
- **Aggregate hit-rate below 55%** — highest risk of the plan. Mitigation: budget 3 person-days at end of sprint for rule-tuning; if still below 55%, extend into Sprint 6 (see Sprint 6 risk).
- Historical price data for the 12 events may itself be sparse or contested (e.g. 2016 ginger crash exact dates) — mitigation: accept "actual direction" annotations from Kathmandu Post archive with source-cited dates and document uncertainty.
- **This is the single hardest sprint** — see follow-up summary at end.

### Sprint 6 — U8 Dashboard MVP views

**Deliverables:**
- FastAPI backend exposing endpoints for facts, forecasts, conflicts, events, backtest results.
- Next.js 15 app-router frontend deployed behind Cloudflare Tunnel + Access (MVP auth per Requirements §7).
- **6 must-have views** (a subset of FR-DASH-2..9, prioritized): Forecast Timeline (FR-DASH-2), Source Drill-Down with S3 link-through (FR-DASH-3), Conflicts Panel with Resolve action (FR-DASH-4), Staleness Panel (FR-DASH-5), Review Queue with single-action approve/reject (FR-DASH-9, FR-HRG-5), Backtest Results (FR-DASH-7).
- Grade View (FR-DASH-6) and Event Calendar Editor (FR-DASH-8) DEFERRED to Sprint 7.
- Dashboard authenticated ingress: NFR-SEC-3, NFR-DASH-10 acceptance.

**Acceptance gate:**
- Operator can log in, view current cardamom Bold 1w forecast, drill from forecast → evidence facts → S3 raw snapshot (end-to-end trust chain).
- Operator can resolve a conflict from the Conflicts Panel end-to-end (FR-DASH-4 acceptance).
- Operator can approve a pending forecast from the Review Queue and see it move from `pending_review` → `human_approved` → alert-eligible (FR-HRG-5 end-to-end).
- Dashboard p95 page load ≤ 3 seconds on Forecast Timeline (NFR-PERF-2).
- Unauthenticated request returns HTTP 401/403 (FR-DASH-10).

**Risks:**
- Next.js 15 + FastAPI + Cloudflare Access wiring is 3 unfamiliar things at once for a solo operator. Mitigation: use Next.js middleware for the Access JWT check; keep pages purely server-rendered.
- Deferred views (Grade View, Event Calendar Editor) risk being permanently deferred if Sprint 7 slips. Mitigation: Sprint 7 has explicit deliverables locking these in.

### Sprint 7 — U9 Alerting + ingestion expansion + backtest tuning

**Deliverables:**
- U9: Telegram bot + SNS email fallback wired (FR-ALERT-1); staleness alert (FR-ALERT-2), ingestion-failure alert with 3-consecutive-fail trigger (FR-ALERT-3), HIGH-forecast-published alert (FR-ALERT-4), INR/NPR peg alert (FR-ALERT-5), DGFT-notice alert (FR-ALERT-6), LLM cost alert (FR-ALERT-7). All 7 alerts unit-tested with synthetic triggers.
- CloudWatch alarms wired to SNS (NFR-OBS-4).
- LLM cost dashboard via Langfuse (FR-ADMIN-5).
- Kill-switch config flag operational.
- Ingestion expansion: **add ginger sources** — Agmarknet API (FR-ING-3), Kalimati homepage + Excel backfill (FR-ING-4/5); **add amriso annual-cadence sources** — Nepal Customs FTS (FR-ING-8), MoALD annual PDF (FR-ING-9).
- Extraction on ginger + amriso data producing `price_facts`.
- Backtest tuning: rerun 12-event backtest with expanded rule set; measure hit-rate improvement.
- Dashboard: Grade View (FR-DASH-6) and Event Calendar Editor with promote-draft-to-active flow (FR-DASH-8, FR-EC-3, FR-HRG-3).

**Acceptance gate:**
- Test alert reaches operator's Telegram within 60 seconds (FR-ALERT-1 acceptance).
- Ginger Dried A 1w and 2w forecasts publishing (FR-FCST-* on ginger anchor).
- Amriso monthly seasonal outlook published for the current month (FR-FCST-3).
- Aggregate backtest hit-rate ≥ 58% (mid-range target).
- Curator can promote a DGFT-drafted event from `draft` to `active` via UI (FR-EC-3, FR-HRG-3 acceptance).
- LLM cost dashboard shows daily / weekly / monthly split by model and phase (FR-ADMIN-5).

**Risks:**
- **Ginger sources are more fragile than cardamom** (Kalimati homepage rebuild risk per Assumption A11). Mitigation: raw HTML snapshots in S3 for every fetch give replay capability if Kalimati changes.
- Amriso extraction may be too sparse for the LLM to reason about (per FR-ING-14, ≤12 facts/year). Mitigation: seasonal outlook explicitly does not require weekly extraction cadence.

### Sprint 8 — Buffer + Build & Test hardening

**Deliverables:**
- Build & Test artifacts: `build-and-test/build-instructions.md`, `unit-test-instructions.md`, `integration-test-instructions.md`, `performance-test-instructions.md`, `build-and-test-summary.md` (per AI-DLC core-workflow.md Build and Test stage).
- Full integration test suite: end-to-end ingest → extract → reconcile → forecast → dashboard for cardamom Bold happy path.
- Perf test: NFR-PERF-1 (24h time-to-signal) measured on a replayed event; NFR-PERF-3 (30-min p95 ingestion).
- Security scans: Trivy on container images; `pip-audit` on Python deps; NFR-SEC-2 PII scan on schemas.
- **First 30-day cost review**: assert AWS + Anthropic combined bill ≤ $200 (NFR-COST-1 acceptance).
- Ops runbook ≤ 5 pages (NFR-MAINT-1).
- 50-snippet extraction test set precision ≥ 90% (FR-EXT acceptance stretch target).
- Documented failure playbooks for the top 5 risks (§8).
- MVP Definition of Done checklist (§6) walked and signed off.

**Acceptance gate:**
- **All 8 items in §6 MVP Definition of Done marked complete with evidence.**
- Cold-recreate stack from `cdk deploy` on a fresh account: succeeds in ≤ 30 minutes (NFR-MAINT-2 acceptance).
- Regression CI job on backtest is green.
- Operator can, in ≤ 5 minutes, produce a 1-page written brief on "why the system is currently forecasting Bold cardamom UP for next week" citing dated evidence.

**Risks:**
- Sprint 8 is deliberately buffered — the primary risk is that Sprints 4 / 5 / 7 have consumed the buffer, in which case Sprint 8 becomes a "must ship what we have" sprint and some Deferred-to-Post-MVP (§7) items expand. This is acceptable and expected.

---

## 5. Parallelizability

**Hard-dependency graph (ASCII, validated for parser compatibility — no special characters other than `-`, `|`, `+`, `<`, `>`, space):**

```
                          U1: Infra Foundation
                          (Sprint 1)
                                |
                                v
                          U2: Core Schema
                          (Sprint 1, parallel to U1)
                                |
              +-----------------+-----------------+
              |                 |                 |
              v                 v                 v
     U3: Ingestion Agent    (waits for   (waits for
     (Sprint 2)              U2 tables)   U2 tables)
              |
              v
     U4: Extraction Agent   <-------- (needs raw content from U3)
     (Sprint 3)
              |
              +-----------------+
              |                 |
              v                 v
     U5: Reconciliation   U6: Forecasting Agent
     Agent (Sprint 3-4)   (Sprint 4)
              |                 |
              +-------+---------+
                      |
                      v
              U7: Backtest Harness   <-- HARD GATE
              (Sprint 5)
                      |
                      v
              U8: Dashboard + API
              (Sprint 6)
                      |
                      v
              U9: Alerting + Ops + expansion
              (Sprint 7)
                      |
                      v
              Build & Test hardening
              (Sprint 8)
```

**Parallelizable pairs:**
- **U1 || U2 in Sprint 1** — CDK infra work is independent of schema authoring; both target the same RDS instance but U2 requires U1 to have provisioned the DB. Practical parallelism: author U2 migrations locally against a Postgres container while U1 CDK deploys; run migrations against RDS as soon as CDK is up.
- **U4 (extraction quality tuning) || U5 (conflict detection) in Sprint 3** — U5's detection layer only needs SQL access to existing (perhaps unreconciled) `price_facts`; it does not require U4 to have hit ≥90% precision. Tuning U4's Nepali test set can run alongside U5's SQL work.
- **U6 Layer A rules authoring || U6 Layer C baseline coding** — deterministic work that can proceed independently of the LLM (Layer B) sprint.
- **U8 Next.js views || Backend FastAPI endpoints** — with a stable OpenAPI contract, frontend and backend are independent.
- **U9 alerting || U9 ingestion expansion in Sprint 7** — different code paths; different acceptance gates.

**Non-parallelizable (hard sequential):**
- U2 must precede U3, U4, U5, U6, U7, U8 (schema is the shared contract).
- U3 must precede U4 (extraction needs raw content).
- U4 must precede U5 (reconciler needs facts to reconcile).
- U4 + U5 must precede U6 (forecaster needs reconciled facts).
- **U6 must precede U7 with hard gate** — you cannot backtest a forecast function that does not exist.
- U7 must precede public-facing U8 use — the dashboard should not show forecasts that have not survived backtest.
- U8 must precede U9's HIGH-forecast-published alert (FR-ALERT-4) because the alert links to the dashboard forecast card.

**Solo-operator caveat:** even where units are theoretically parallelizable, a solo operator working 15–25 hours/week can only context-switch productively between at most 2 units in a sprint. The sprint plan (§4) reflects this by keeping most sprints to 1–2 units.

---

## 6. MVP Definition of Done

**Explicit checklist — every item requires evidence, not assertion:**

- [ ] **All 3 commodities have at least 1 daily Tier-1 signal ingesting** (evidence: `SELECT commodity, MAX(observed_at) FROM price_facts WHERE source_tier=1 GROUP BY commodity;` shows 3 rows all within staleness threshold — cardamom ≤7d, ginger ≤5d, amriso ≤30d per FR-FCST-9)
- [ ] **Extraction has ≥90% precision on the hand-labeled Nepali test set (50 snippets)** (evidence: eval-run report in `aidlc-docs/construction/build-and-test/extraction-eval-report.md`; FR-EXT-1..7 acceptance)
- [ ] **Reconciliation surfaces at least 1 conflict per week on average during normal operation** (evidence: `SELECT DATE_TRUNC('week', created_at), COUNT(*) FROM conflicts;` over trailing 4 weeks; validates FR-REC-1 detection is live-firing)
- [ ] **1w and 2w directional forecasts published for cardamom (Bold + Jumbo Jet grades) and ginger (fresh)** (evidence: `forecasts` table has recent-24h rows for each combination; FR-FCST-1..12 acceptance)
- [ ] **Backtest scores ≥ 55% directional hit-rate on the 12 historical shock events** (§2.6) (evidence: `backtest_runs` table + `backtest_report.md`; FR-BT-1..6 acceptance; note that 55% is the low-end of the 58–68% target range — below 55% means the forecast layer is not trustworthy and MVP is not done)
- [ ] **Dashboard shows: current forecasts, source drill-down, staleness banner, conflicts inbox, review queue, backtest results** (evidence: screenshots or Playwright smoke test recording; FR-DASH-2/3/4/5/7/9 acceptance)
- [ ] **Total monthly cloud + API cost < $200** (evidence: first-30-day AWS invoice + Anthropic invoice combined; NFR-COST-1 acceptance)
- [ ] **Human review gate operational — no HIGH-badge forecast auto-publishes; no anchor-grade conflict auto-commits** (evidence: unit test showing a HIGH forecast stuck in `pending_review` until human action; FR-HRG-1..5 acceptance)

**Note on realism:** the 55% backtest floor is a hard fail-safe. The realistic target (Requirements §10 / Research 04-§10.2) is 58–68%. The gap between 55% and 58% is Sprint 7's tuning budget.

---

## 7. Deferred to Post-MVP

From Requirements §12 (verbatim), plus additions this plan concludes must slip:

**From Requirements §12 (out of scope, unchanged):**
- Automated order execution / trading integration
- Mobile app (browser-only dashboard at MVP; alerts on phone via Telegram)
- Multi-user auth & role-based access (single operator model)
- Additional commodities (no turmeric, chilli, tea, coffee)
- Non-Nepal-origin commodity forecasts
- Daily-cadence point-price forecasts
- 3-month directional forecasts
- Amriso 1-week / 2-week forecasts (seasonal only per FR-FCST-3)
- Cross-region AWS DR (single-AZ single-region at MVP)
- Twitter/X, Facebook, WhatsApp ingestion (ToS-blocked)
- Bedrock AgentCore hosting migration
- TimescaleDB / OpenSearch Serverless

**Additional deferrals concluded by this plan:**
- **Cardamom Ordinary-grade 1w/2w forecasts published live** — MVP includes Bold + Jumbo Jet only per §6. Ordinary is derived via anchor-and-spread (FR-FCST-10) but publication of Ordinary as a distinct forecast tile is deferred to prove Bold + Jumbo first. (Reason: incremental risk; grade-spread compression in bull markets per Ref 04-§8.2 needs more real-run data to validate.)
- **Multi-AZ RDS + dual-Fargate production tier** — MVP is single-AZ (NFR-AVAIL-1 accepts this). Production-hardened tier per Requirements §5.2 is a post-MVP upgrade.
- **Cognito Hosted UI auth** — MVP uses Cloudflare Tunnel + Access (Requirements §7.4). Cognito is the production-tier target.
- **Adversarial-second-pass tuning** — FR-FCST-12 is implemented in Sprint 4, but the 0.15 confidence-downgrade coefficient is a first-cut value; systematic recalibration against the backtest is post-MVP.
- **Voyage AI embeddings + pgvector semantic RAG on articles** — the fact store retrieval is by structured filter (`commodity, grade, market, as_of_date_range`) at MVP. Vector-similarity retrieval of "analogue events" for Layer B's prompt (Ref 04-§3.5 `rag_retrieve_analogues`) is implemented as a simple keyword+date filter at MVP; true embedding-based analogue retrieval is post-MVP.
- **Bedrock fallback exercise** — NFR-AVAIL-3 documents Bedrock as a fallback, but a live failover drill is post-MVP.
- **50+ Tier-3 news source expansion** — Sprint 2/7 delivers 4 news sites (Kathmandu Post, HimalPress, Nepali Times, Rising Nepal). Expanding to the full 30+ source registry is post-MVP.
- **Manual price-report submission form** for one exporter/co-op partner (Risk R3 mitigation from Requirements §11) — deferred; no partner identified at MVP scope.
- **Streamlit vs Next.js reconciliation** — this plan uses Next.js 15 per user's explicit lock, but the requirements doc says Streamlit. Either amend Requirements or accept the deviation formally in Application Design.

---

## 8. Risks to the Plan Itself (Delivery Risks)

Top 5, ranked by likelihood × impact on hitting the 8-week timeline:

| # | Delivery risk | Likelihood | Impact | Mitigation baked into plan |
|---|---|---|---|---|
| **DR1** | **Source API dies mid-build** — Spices Board changes URL, Kalimati rebuilds, DGFT retires the notification page, data.gov.in throttles the API key. Loss of any Tier-1 source in Sprints 2–3 forces adapter rework and delays extraction. | High (research 03-§13-Risk-2 already flags this) | High (blocks entire ingest chain) | Raw HTML in S3 for every fetch (FR-ING-12) → replay-testable. Weekly extraction eval on golden HTMLs so a source rebuild is detected as a precision cliff. Documented fallbacks per source in Requirements §7. Sprint 8 buffer absorbs single-source recovery time. |
| **DR2** | **LLM extraction quality below the ≥90% bar on Nepali test set at Sprint 3 gate** — forces Sprint 4 to burn cycles on prompt tuning rather than moving to Layer A/B. If precision plateau is at 82–85%, MVP still ships (§6 requires ≥90% but the plan accepts a Sprint 8 catch-up push). | Medium | High | 50-snippet hand-labeled test set curated starting Sprint 2 (not Sprint 3). Adversarial-second-pass at forecast time is a downstream safety net (FR-FCST-12). Amomum-vs-Elettaria and cascade tests are automated regression tests, so quality slippage is detected quickly. |
| **DR3** | **Cost overrun during backtest / re-run phase** — Sprint 5 backtest re-runs Layer B on 12 events × forecast horizons × rule iterations = potentially 100+ Sonnet 4.6 runs. Combined with production ingestion, could push July bill over $200. | Medium | Medium | Hard token budget per forecast run (NFR-COST-3 aborts with `token_budget_exceeded`). Langfuse per-trace cost alerts (FR-ALERT-7). Backtest runs use cached facts (no fresh LLM extraction during backtest). Haiku is used for extraction; Sonnet only for reasoning. Cost check every sprint. |
| **DR4** | **Solo-operator burnout** — a solo operator working part-time cannot sustain 8 back-to-back sprints without a break. Sprints 5 (backtest) and 6 (dashboard) are cognitively different work and either could stall for 1–2 calendar weeks. | Medium | High (delays cascade linearly) | Sprint 8 is explicit buffer. Sprint scope is honestly set to 15–25 hrs/week, not 40. Ops runbook is written in Sprint 8 to reduce ongoing overhead. Kill-switch (FR-ADMIN, U9) allows halting scheduled runs during operator downtime without dashboard breakage. |
| **DR5** | **Scope creep** — the operator (who is also the PM) accepts a "small addition" mid-sprint (e.g. adding turmeric as a 4th commodity, or adding a Grafana ops dashboard because Streamlit does it better) and slips 1–2 sprints. | Medium | High | This workflow-plan.md is the scope contract. Post-MVP list in §7 is exhaustive. Any addition requires a formal amendment (via Requirements Analysis re-open) — not an in-sprint decision. All 9 units have locked scope in §3. |

**Secondary delivery risks tracked but not top-5:** Anthropic rate-limit incidents (mitigated by Bedrock fallback NFR-AVAIL-3), AWS us-east-1 outage (accepted at MVP per NFR-AVAIL-1), LangGraph 0.6.x → 0.7.x breaking upgrade (pinned in `pyproject.toml` per Assumption A12), operator laptop failure (mitigated by CDK re-deploy from any fresh Cloud9 environment per NFR-MAINT-2).

---

## 9. Approval Gates

**AI-DLC discipline:** after each unit's Code Generation completes, the user must approve before moving to the next unit. Explicit list of approval gates:

**Inception-phase gates (before construction begins):**
- **G-INC-1:** User Stories approval (parallel doc, held separately)
- **G-INC-2:** This Workflow Plan approval (approval means the sprint plan, unit set, and MVP DoD are contract) — **← this document**
- **G-INC-3:** Application Design approval
- **G-INC-4:** Units Generation approval (final unit numbering, scope, dependency graph)

**Construction-phase gates (per unit, after Code Generation completes for that unit):**
- **G-U1:** Infra Foundation approved (evidence: Sprint 1 acceptance gate met, first bill ≤ $5 for the week)
- **G-U2:** Core Schema & Migrations approved (evidence: seed data present, PIT query index verified)
- **G-U3:** Ingestion Agent approved (evidence: 5 consecutive daily Spices Board runs, robots.txt clean, S3 replay-fetch works, denylist enforced)
- **G-U4:** Extraction Agent approved (evidence: ≥85% precision on 50-snippet test set as Sprint 3 exit; ≥90% at Sprint 8; anti-confusion unit test green; cascade test green)
- **G-U5:** Reconciliation Agent approved (evidence: end-to-end conflict → AI-proposed resolution → anchor-grade human-review works)
- **G-U6:** Forecasting Agent approved (evidence: first live cardamom Bold 1w + 2w forecasts with ≥3 evidence-fact-IDs; adversarial pass stored; defer-to-baseline behavior verified)
- **G-U7:** Backtest Harness approved — **HARD GATE, no downstream unit may proceed if this fails** (evidence: 12-event replay with metrics; leakage-diff test green; CI regression job wired; aggregate hit-rate ≥ 55%)
- **G-U8:** Dashboard & API approved (evidence: operator can drill from forecast → evidence → S3 raw; auth works; NFR-PERF-2 met)
- **G-U9:** Alerting & Ops approved (evidence: 7 alert types tested with synthetic triggers; cost dashboard live; kill-switch tested)

**Build & Test gate:**
- **G-BT:** Build & Test approval (evidence: all 8 items in §6 MVP DoD checked with cited evidence)

**Operations phase:** placeholder per AI-DLC spec — no gate applies at MVP.

---

*End of Workflow Plan. Awaiting user approval before Application Design.*
