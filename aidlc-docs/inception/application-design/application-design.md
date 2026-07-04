# Application Design — Nepal Cash-Crop Price Forecasting Agent System (`himalayan-arb`)

**Version:** 1.0 (draft for approval)
**Date:** 2026-07-04
**Author:** Principal Solution Architect (AI-DLC Inception, Application Design stage)
**Status:** Awaiting user approval before Units Generation
**Input artifacts:**
- `aidlc-docs/inception/requirements/requirements.md` v1.0 (60+ FRs, 20+ NFRs)
- `aidlc-docs/inception/user-stories/user-stories.md` v1.0 (63 stories, 25 MVP-Must)
- `aidlc-docs/inception/user-stories/personas.md` v1.0 (Rajesh / Priya / Admin / Fatima)
- `aidlc-docs/inception/plans/workflow-plan.md` v1.0 (9 units, 8-sprint plan)
- `aidlc-docs/inception/research/03-architecture.md` (locked stack)
- `aidlc-docs/inception/research/04-forecasting-methodology.md` (forecasting pipeline)

**Locked technology decisions carried in from Workflow Plan (unchanged in this stage):**
- Orchestration: LangGraph 0.6.11 self-hosted on AWS Fargate
- LLMs: Anthropic direct API — Claude Sonnet 4.6 for reasoning/reconciliation, Claude Haiku 4.5 for extraction
- Database: Postgres 16 on RDS with `pgvector` + `pg_partman`
- Frontend: Next.js 15 (app router) + FastAPI backend
- Infra as code: AWS CDK v2 Python; region `us-east-1`
- Realistic accuracy target: 58–68% directional hit-rate on 1w+2w horizons for Cardamom Bold and Ginger Dried A anchor grades

---

## 1. Design Overview

### 1.1 Architectural style

`himalayan-arb` is an **event-driven agentic data pipeline** with three defining properties:

1. **Durable, inspectable state.** All fact-store rows, forecast rows, LLM-call rows, event-calendar rows, and reconciliation rows live in Postgres 16 (RDS). LangGraph's Postgres-backed checkpointer persists per-run state after every node transition so crashes recover cleanly.
2. **Evidence-first, append-only fact-store.** Every forecast carries a mandatory array of ≥ 3 dated fact-store IDs (FR-FCST-4). Facts are immutable after write (FR-FS-2); corrections are new rows with `supersedes=<old_id>`. Point-in-time replay via `observed_at` and `ingested_at` timestamps drives the backtest harness.
3. **Human review gate on all "actionable" forecasts.** No forecast with confidence ≥ 0.75 (HIGH badge), conflict_flag=true, or an anchor-grade conflict in the 7-day forecast window is published without an explicit human approval (FR-HRG-1/2/4).

The system is neither a real-time streaming system nor a batch analytics warehouse. It is a scheduled pipeline (EventBridge → SQS → Fargate worker → LangGraph runs) with a review-loop UX layered on top.

### 1.2 Deployment topology at a glance

- **1 Fargate service — API tier** (Next.js 15 SSR + FastAPI backend + Langfuse UI): serves the dashboard, review actions, admin surfaces, and the internal REST API consumed by the dashboard.
- **1 Fargate service — Worker/Agent tier** (LangGraph worker + Playwright chromium): long-polls SQS, executes ingestion / extraction / reconciliation / forecast runs. Idempotent nodes; crash-safe via the Postgres checkpointer.
- **RDS Postgres 16** (`db.t4g.micro` Single-AZ at MVP; upgrade path to Multi-AZ documented per NFR-AVAIL-2): the shared fact-store, forecast-store, calendar, sources_registry, ingestion_runs, llm_calls, conflicts, backtest_runs, and LangGraph checkpointer.
- **S3** (`nepricer-raw-snapshots-<account>-us-east-1`): content-hashed, immutable raw HTML/PDF/JSON payloads (FR-ING-12), 24+ month retention; per-event backtest report artifacts (FR-BT-6).
- **EventBridge Scheduler → SQS main → SQS DLQ**: cron-driven per-source dispatch. Fargate worker long-polls; failed messages after 3 receives go to DLQ with a CloudWatch alarm.
- **Secrets Manager**: Anthropic API key, Tavily API key, DB credentials, Telegram bot token, Cloudflare Access JWT signing config, data.gov.in API key.
- **CloudWatch**: structured JSON logs across ingestion → extraction → reconciliation → forecast, correlation IDs preserved; metrics for cost/day, ingestion success rate, DLQ depth, review-queue depth, forecast publish rate.
- **Cloudflare Tunnel + Cloudflare Access** (MVP auth): dashboard ingress. Cognito Hosted UI is the documented production-tier upgrade path (NFR-AVAIL-2).

### 1.3 Key design principles

1. **Dated, sourced facts always.** No fact enters the store without a `primary_source_id` and either an `as_of_date` (effective) or an explicit low-confidence marker per FR-EXT-4. No forecast is published without `evidence_fact_ids[] ≥ 3` (FR-FCST-4).
2. **Never silently overwrite.** All state-carrying tables (`price_facts`, `event_calendar`, `forecasts`, `conflicts`, `sources_registry`, grade taxonomy) are append-only-with-`supersedes`. In-place UPDATE privileges are revoked from the application DB role.
3. **Per-commodity-per-grade forecasts.** Each `(commodity, grade, horizon)` tuple gets its own forecast row per run — Cardamom Bold 1w, Cardamom Bold 2w, Cardamom Jumbo Jet 1w, etc. Anchor-and-spread derivation (Jumbo Jet ≈ 0.93×Bold ± 3%) is a first-class flag (`derivation=anchor_and_spread`).
4. **Human gate on actionable forecasts.** HIGH badge (≥0.75 confidence), `conflict_flag=true`, and anchor-grade conflicts in the 7-day window route to a review queue. The system publishes nothing "actionable" that a human has not seen.
5. **Traceability as the product.** The system's trust anchor is not headline accuracy; it is that every claim resolves back to (a) dated evidence facts, (b) a raw S3 payload byte-identical to what was originally fetched, and (c) an audit trail of every LLM call, prompt version, and human review action.
6. **Cost discipline as a first-class constraint.** Hard per-forecast token budget (NFR-COST-3), per-day LLM cost alerts at $8 (FR-ALERT-7), kill-switch config flag that halts scheduled runs, tiered model routing (Haiku for extraction, Sonnet only for reasoning).
7. **Solo-operator maintainability.** Every architectural decision is justifiable in "one person part-time can keep this running" terms (NFR-MAINT-1). No microservices proliferation; two Fargate services and one RDS. All infra IaC via CDK; deploys are `git push` (NFR-MAINT-2/3).

---

## 2. Component Architecture (top-level)

### 2.1 ASCII diagram

```
+----------------------------------------------------------------------+
|                       External Data Sources                          |
|                                                                      |
|  +-------------+  +-------------+  +-------------+  +-------------+   |
|  | Spices      |  | Agmarknet   |  | Kalimati    |  | Kathmandu   |   |
|  | Board India |  | data.gov.in |  | Market NP   |  | Post RSS    |   |
|  +-------------+  +-------------+  +-------------+  +-------------+   |
|  +-------------+  +-------------+  +-------------+  +-------------+   |
|  | Nepal DoC   |  | DGFT India  |  | NRB Forex   |  | HimalPress  |   |
|  | Customs FTS |  | Notices     |  | API         |  | / NepalTms  |   |
|  +-------------+  +-------------+  +-------------+  +-------------+   |
+----------------------------------------------------------------------+
              |
              | HTTPS (rate-limited, robots.txt-respectful)
              v
+----------------------------------------------------------------------+
|                       C.3 Ingestion Layer                            |
|                                                                      |
|  +------------------+   +-------------------------+                  |
|  | EventBridge      |-->| SQS main + DLQ          |                  |
|  | Scheduler (cron) |   +-------------------------+                  |
|  +------------------+              |                                 |
|                                    v                                 |
|  +-------------------------------------------------------------+     |
|  | Fargate Worker: Fetcher nodes (aiolimiter, Playwright pool)|     |
|  | -> writes raw payloads to S3 (content-hashed keys)         |     |
|  | -> writes articles/rows metadata to Postgres               |     |
|  +-------------------------------------------------------------+     |
+----------------------------------------------------------------------+
              |
              | article_ids / fact_candidates
              v
+----------------------------------------------------------------------+
|                       C.4 Extraction Layer                           |
|                                                                      |
|  +-------------------------------------------------------------+     |
|  | LangGraph node: extract_price_facts                        |     |
|  | -> Claude Haiku 4.5 tool-call (JSON schema)                |     |
|  | -> Amomum-vs-Elettaria disambiguation                      |     |
|  | -> grade normalisation vs grade_taxonomy                   |     |
|  | -> event_type classification                               |     |
|  +-------------------------------------------------------------+     |
+----------------------------------------------------------------------+
              |
              | new price_facts / event_facts (append-only)
              v
+----------------------------------------------------------------------+
|            C.2 Fact Store (Postgres 16 on RDS)                       |
|                                                                      |
|  +-----------------+  +----------------+  +-------------------+      |
|  | price_facts     |  | articles       |  | event_calendar    |      |
|  | (partitioned    |  |                |  | (versioned)       |      |
|  |  monthly)       |  |                |  |                   |      |
|  +-----------------+  +----------------+  +-------------------+      |
|  +-----------------+  +----------------+  +-------------------+      |
|  | forecasts       |  | conflicts      |  | grade_taxonomy    |      |
|  +-----------------+  +----------------+  +-------------------+      |
|  +-----------------+  +----------------+  +-------------------+      |
|  | sources_reg     |  | ingestion_runs |  | llm_calls         |      |
|  +-----------------+  +----------------+  +-------------------+      |
|  +-----------------+  +----------------+  +-------------------+      |
|  | backtest_runs   |  | human_review   |  | LangGraph         |      |
|  |                 |  | _actions       |  | checkpointer      |      |
|  +-----------------+  +----------------+  +-------------------+      |
|                                                                      |
|  + Object Store: S3 raw_snapshots (content-hashed, immutable) +      |
+----------------------------------------------------------------------+
              |
              | queries (structured filter + point-in-time)
              v
+----------------------------------------------------------------------+
|             C.5 Reconciliation Layer                                 |
|                                                                      |
|  +-------------------------------------------------------------+     |
|  | LangGraph node: detect_conflicts  (SQL >15% divergence)     |     |
|  | LangGraph node: propose_resolution (Sonnet 4.6)             |     |
|  | -> routes anchor-grade to human review queue                |     |
|  | -> caps single-source-cascade corroboration at 1            |     |
|  +-------------------------------------------------------------+     |
+----------------------------------------------------------------------+
              |
              | reconciled facts + conflict_flags
              v
+----------------------------------------------------------------------+
|             C.6 Forecasting Layer                                    |
|                                                                      |
|  +-------------------------------------------------------------+     |
|  | Layer A: Rule engine (25 rules, versioned effective_at)     |     |
|  | Layer B: Sonnet 4.6 reasoning agent (evidence-cited JSON)   |     |
|  | Layer C: Seasonal-naive directional baseline                |     |
|  | Layer D: Reconciliation + defer-to-baseline gate            |     |
|  | Confidence formula (5-subscore weighted geometric mean)     |     |
|  | Adversarial second-pass (Sonnet, counter-argument)          |     |
|  | Grade anchor-and-spread derivation                          |     |
|  +-------------------------------------------------------------+     |
+----------------------------------------------------------------------+
              |
              | forecasts (review_status = pending_review or auto_published)
              v
+----------------------------------------------------------------------+
|             C.7 Human Review Gate                                    |
|                                                                      |
|  +-------------------------------------------------------------+     |
|  | Review Queue (forecasts + conflicts + draft events)         |     |
|  | -> Approve / Reject / Edit-and-Approve                      |     |
|  | -> writes human_review_actions audit rows                   |     |
|  +-------------------------------------------------------------+     |
+----------------------------------------------------------------------+
              |
              | approved forecasts / committed conflict resolutions
              v
+----------------------------------------------------------------------+
|             C.8 Dashboard and API (Fargate API tier)                 |
|                                                                      |
|  +---------------------+   +----------------------------------+      |
|  | Next.js 15 SSR      |<->| FastAPI backend                  |      |
|  | (Forecast Timeline, |   | GET /forecasts, /facts, /events, |      |
|  |  Review Queue,      |   | /conflicts, /backtest, /sources, |      |
|  |  Source Drill-Down, |   | POST /forecasts/{id}/review, etc.|      |
|  |  Grade View, ...)   |   |                                  |      |
|  +---------------------+   +----------------------------------+      |
|              ^                                                       |
|              | HTTPS via Cloudflare Tunnel + Access (auth)           |
|              |                                                       |
|          +---+---+                                                   |
|          | User  |  (Rajesh / Priya / Admin — same physical person)  |
|          +-------+                                                   |
+----------------------------------------------------------------------+
              |
              | forecast_id, event triggers
              v
+----------------------------------------------------------------------+
|             C.9 Alerting and Observability                           |
|                                                                      |
|  +--------------------+  +--------------------+  +----------------+  |
|  | CloudWatch metrics |  | Telegram Bot API   |  | Langfuse (LLM  |  |
|  | + alarms           |->| (+ SNS email       |  | trace / cost)  |  |
|  | (cost/day, DLQ,    |  |  fallback)         |  |                |  |
|  |  staleness, ...)   |  |                    |  |                |  |
|  +--------------------+  +--------------------+  +----------------+  |
|                                                                      |
|                    C.1 Infra Foundation (CDK)                        |
|          VPC + private subnets + Secrets Manager + IAM/OIDC          |
+----------------------------------------------------------------------+
```

**Alignment note:** Every line in each ASCII box uses `+`, `-`, `|`, `<`, `>`, `v`, `^`, spaces, and alphanumerics only — no Unicode box-drawing characters (per `common/ascii-diagram-standards.md`).

### 2.2 Component-to-unit mapping

Each component `C.n` in this document maps 1:1 to a Unit `Un` from `workflow-plan.md` §3. Numbering matches to keep downstream Units Generation and Construction phases traceable.

| Component | Unit | Effort tier (from workflow-plan.md) |
|---|---|---|
| C.1 Infra Foundation | U1 | M (5–8 person-days) |
| C.2 Core Schema and Fact Store | U2 | M (5–7 person-days) |
| C.3 Ingestion Agent | U3 | L (10–14 person-days) |
| C.4 Extraction Agent | U4 | L (10–12 person-days) |
| C.5 Reconciliation Agent | U5 | M (5–7 person-days) |
| C.6 Forecasting Agent | U6 | L (10–14 person-days) |
| C.7 Backtest Harness | U7 | L (8–12 person-days) |
| C.8 Dashboard and API | U8 | L (10–14 person-days) |
| C.9 Alerting and Ops | U9 | M (5–7 person-days) |

**Note on the Human Review Gate:** it is a *cross-cutting UX surface* implemented in C.8 (Dashboard/API) but with routing logic owned by C.5 (Reconciliation) and C.6 (Forecasting). It is not a standalone unit in this design; treating it as one would double-count effort.

---

## 3. Component-by-Component Detail

### C.1: Infra Foundation

**Responsibility.** Stand up and version-control all AWS baseline resources — VPC, private subnets (no NAT gateway; SG-restricted egress), RDS Postgres 16, S3 buckets, ECR repositories, Fargate cluster and task definitions, ALB, Cloudflare Tunnel connector, Secrets Manager, EventBridge Scheduler, SQS main + DLQ, CloudWatch log groups, GitHub Actions OIDC role. Establishes IaC + CI/CD conventions so subsequent components deploy on `git push`.

**Public interface / API.**
- CDK Python constructs exported for downstream units: `NepricerVpc`, `NepricerRds`, `NepricerS3Buckets`, `NepricerFargateCluster`, `NepricerSchedulerToSqs`, `NepricerSecrets`, `NepricerObservability`.
- CloudFormation exports for cross-stack refs: VPC ID, private subnet IDs, Fargate SG ID, RDS endpoint (secret ARN), SQS queue URLs, S3 bucket ARNs.
- No runtime interface (CDK is build-time only).

**Internal collaborators.** None at runtime. Consumed by every other component at deploy time.

**External dependencies.**
- AWS CDK v2 Python (aws-cdk-lib ≥ 2.150, constructs ≥ 10.3) — pinned per NFR-MAINT-5.
- GitHub Actions with OIDC federation to an IAM deploy role (NFR-MAINT-3).
- Cloudflare account for Tunnel + Access (MVP auth).

**State ownership.** No database tables. Owns AWS resource state via CloudFormation.

**Consumes.** GitHub repository, AWS account credentials via OIDC, Cloudflare API token (bootstrap-only).

**Failure modes and recovery.**
- CDK deploy failure → rollback to last-known-good CloudFormation stack; no partial live state.
- Secrets Manager rotation misconfigured → alarms on secret age > 90 days; manual rotation via FR-ADMIN-4 UI hook (US-10.4).
- VPC / subnet exhaustion → capacity planning documented in ops runbook; MVP-scale traffic is far below limits.
- **Cold-recreate acceptance:** `cdk deploy` from a fresh AWS account succeeds in ≤ 30 minutes (NFR-MAINT-2, workflow-plan Sprint 1 gate).

**Business rules encoded.**
- **No public RDS endpoint** (NFR-SEC-4): DB SG only allows Fargate SG ingress on port 5432.
- **No NAT gateway** (cost): outbound egress via SG-restricted rules for the whitelisted external hosts in `sources_registry` + Anthropic API + Tavily + AWS service endpoints (NFR-SEC-6).
- **All secrets in Secrets Manager** (NFR-SEC-1): no env-var secrets in Fargate task defs at deploy time except pointers to Secrets Manager ARNs.
- **CloudTrail auditing enabled on Secrets access** (NFR-SEC-5).
- **Cost baseline ≤ $50/mo fixed floor** (NFR-COST-1 basis): validated by first-week AWS bill snapshot.

**Traceability.** NFR-SEC-1/4/5/6, NFR-MAINT-1/2/3, NFR-AVAIL-1, NFR-COST-1 (fixed-floor portion).

---

### C.2: Core Schema and Fact Store

**Responsibility.** Own the Postgres 16 schema for the entire fact ledger, forecast store, event calendar, sources registry, observability tables, and LangGraph checkpointer. Enforce append-only immutability via DB privileges (FR-FS-2), monthly partitioning of `price_facts` via `pg_partman` (§7), pgvector HNSW indexes for post-MVP embedding retrieval, and point-in-time replay indexes on `observed_at` + `ingested_at` (FR-FS-4).

**Public interface / API.**
- Alembic migration chain (application-managed, forward-only) with a rollback contract for the last N=3 migrations only.
- Postgres schemas + views documented in §7 below; consumed by every other component via SQLAlchemy 2.x models + read-only views for the API tier.
- A single Python module `nepricer.db` exposing session factories, migration entry point, and typed query helpers (`fact_store.query(...)`, `forecast_store.write(...)`, `event_calendar.active_in(...)`).

**Internal collaborators.** Consumed by C.3 (writes `ingestion_runs`, `articles`), C.4 (writes `price_facts`, `event_facts`, `llm_calls`), C.5 (writes `conflicts`), C.6 (writes `forecasts`, `llm_calls`), C.7 (writes `backtest_runs`), C.8 (reads everything, writes `human_review_actions`), C.9 (reads `llm_calls`, `ingestion_runs`).

**External dependencies.**
- Postgres 16 on RDS (locked stack).
- Extensions: `pgvector` 0.8.x, `pg_partman` 5.x, `pgcrypto` (UUID generation).
- Python: SQLAlchemy 2.0.x, Alembic 1.13.x, `psycopg[binary,pool]` 3.2.x.

**State ownership.** Writes DDL for every table listed in §7. Owns the initial seed data:
- `grade_taxonomy` (8 initial rows per requirements §6.4).
- `sources_registry` (~15 rows per requirements §7).
- `event_calendar` (≥ 10 active recurring events per FR-EC-2 / US-5.2).

**Consumes.** Only C.1 (RDS instance, VPC ingress) at deploy time.

**Failure modes and recovery.**
- Migration failure mid-deploy → Alembic transactional migration rolls back; CI job fails; deploy aborts.
- `pg_partman` monthly partition maintenance failure → cron job on the API Fargate task retries hourly; CloudWatch alarm on `partman_run_maintenance_error_count`.
- pgvector index corruption (rare) → HNSW rebuild script documented in ops runbook.
- **Immutability enforcement failure:** if the app role somehow gains UPDATE privileges on `price_facts` or `forecasts`, the CDK deploy step re-applies GRANTs on every deploy; a nightly `information_schema.table_privileges` audit query alerts on drift.

**Business rules encoded.**
- **Append-only ledger** (FR-FS-2): the `nepricer_app` role has `INSERT` + `SELECT` on `price_facts`, `forecasts`, `event_calendar`, `conflicts`, `articles`; no `UPDATE`/`DELETE`. Corrections use new rows with `supersedes=<old_id>`.
- **Stable, addressable fact IDs** (FR-FS-5): `price_fact_id` is a `UUID` PRIMARY KEY; the composite content-hashed URI `fact:{YYYY-MM-DD}:{source_slug}:{content_hash}` is computed as a generated column for external addressability.
- **Point-in-time replay indexes** (FR-FS-4): `(observed_at, ingested_at)` combined index on `price_facts`; every backtest query filters `observed_at < D AND ingested_at < D` strictly less-than.
- **Retention** (FR-FS-3, NFR-COST-1): `price_facts` and `articles` ≥ 60 months; raw S3 snapshots ≥ 24 months via S3 lifecycle rules; `llm_calls` ≥ 12 months.
- **Grade-code integrity** (FR-EXT-6): `price_facts.grade` is either NULL (ungraded) or FK to `grade_taxonomy.grade_code` — enforced by trigger, not just app logic.
- **PII scan** (NFR-SEC-2): CI job scans schema against a denylist of PII column names (`email`, `phone`, `national_id`, ...); fail on any match.

**Traceability.** FR-FS-1/2/3/4/5, FR-EC-1/2/4, FR-EXT-6, NFR-COST-1, NFR-SEC-2, NFR-OBS-2/3, US-1.6, US-5.1, US-5.2.

---

### C.3: Ingestion Agent

**Responsibility.** Scheduled and event-driven fetch layer for all Source Registry entries. Enforces per-domain politeness (`aiolimiter` token buckets, `robots.txt` via `urllib.robotparser`, truthful User-Agent), the hard-coded denylist (Twitter/X, Facebook, WhatsApp, `agmarknet.gov.in` direct, e-NAM), content-hashed raw payload archival to S3, and structured logging of every run to `ingestion_runs`. Does NOT extract structured facts — hands raw payloads to C.4.

**Public interface / API.**
- LangGraph nodes: `fetch_source(source_id, run_id) -> IngestionRunResult`, `list_scheduled_sources(now) -> [source_id]`.
- Source adapter contract: each source has a Python class implementing `SourceAdapter` protocol (`fetch()`, `parse_metadata()`, `list_new_urls()` for RSS-like, `list_new_records()` for API-like).
- SQS message schema (from EventBridge Scheduler): `{source_id: int, run_type: 'scheduled'|'manual'|'backfill', triggered_at: iso8601}`.

**Internal collaborators.** Reads C.2 `sources_registry` for schedule + rate-limit config; writes C.2 `articles`, `ingestion_runs`, and S3 raw snapshots; enqueues to the extraction queue consumed by C.4.

**External dependencies.**
- External APIs and sites listed in requirements §7: Spices Board India (`indianspices.com`), data.gov.in Agmarknet API, Kalimati Market (`kalimatimarket.gov.np` homepage only), NRB Forex API (`nrb.org.np/api/forex/v1/rates`), Kathmandu Post / HimalPress / Nepali Times, Nepal DoC (`customs.gov.np`), MoALD (`moald.gov.np`), DGFT (`dgft.gov.in/CP/?opt=notification`).
- Libraries: `httpx` 0.27.x async, `feedparser` 6.x, `playwright` 1.51+ (chromium only), `aiolimiter` 1.1.x, `beautifulsoup4` 4.12.x, `python-dateutil` 2.9.x, `openpyxl` 3.1.x (Kalimati Excel backfill).
- Tavily API (deterministic search) — FR-ING side effect for ad-hoc discovery only, not primary ingestion.

**State ownership.** Writes:
- `ingestion_runs` — one row per scheduled/ad-hoc attempt (NFR-OBS-3).
- `articles` — one row per fetched news article; keyword-tagged (FR-ING-7).
- S3 `nepricer-raw-snapshots-<account>` — content-hashed raw bytes (FR-ING-12).
- `sources_registry.last_success_at`, `last_error` — updated in-place (this is intentionally NOT append-only; a source's live health is a small, bounded, one-row-per-source status field, not a ledger).

**Consumes.** `sources_registry` (schedule, rate limits, enabled flag), Secrets Manager (per-source API keys), C.2 grade_taxonomy for downstream reference-integrity in article tagging.

**Failure modes and recovery.**
- **HTTP error / timeout** → exponential backoff `2^n` up to 4 attempts per call. On 3 consecutive full-run failures per source, fire FR-ALERT-3 via C.9 (US-8.2). SQS `maxReceiveCount=3` → DLQ.
- **Rate-limit breach** → `aiolimiter` token bucket enforces per-domain caps; violations counter targets 0 over 24h (US-1.1 acceptance).
- **`robots.txt` blocks** → skip the URL; do not retry (NFR-RATE-3).
- **Denylist attempt** → hard-fail before network call (US-1.8, FR-ING-15) — enforced in code, not database, via a module-level constant.
- **Playwright chromium OOM** → task memory bounded to 2 GB in prod task def; Playwright browser pool of 1 at MVP; alert on repeated OOM kills.
- **Source URL structure changes** (highest delivery risk DR1) → raw HTML in S3 gives replay capability; source adapter fails-fast with a diagnostic; operator patches adapter in Admin dashboard via `sources_registry` config toggle (US-10.1); container rebuild required only for code changes.
- **Degraded mode** — if a Tier-1 source is dark for > staleness window, C.6 emits FLAT with `suppressed_reason='tier1_stale'`; ingestion side keeps trying with backoff; staleness banner surfaces on dashboard (US-1.4).

**Business rules encoded.**
- **Per-domain rate limits** (FR-ING-13, NFR-RATE-1): Spices Board ≤ 1 req/2s; Kalimati ≤ 1 req/5s; Tier-3 news ≤ 1 req/hr per domain. Configured in `sources_registry.rate_limit_rps`.
- **Truthful User-Agent + contact email** (NFR-RATE-2): baked into `httpx` client factory at module load; no override paths.
- **Raw payload immutability** (FR-ING-12): S3 keys = `{yyyy}/{mm}/{dd}/{source_slug}/{sha256}.{ext}`; bucket policy denies overwrite (`s3:PutObject` with `s3:ObjectOwnership=bucket-owner-enforced` and versioning enabled).
- **Amriso annual-only cadence** (FR-ING-14): `sources_registry.poll_frequency='annual'` for Nepal Customs FTS (broom grass rows); Amriso `price_facts` row rate ≤ 12/year is NOT a data-quality alert.
- **DGFT keyword filter** (FR-ING-10): HS 0908, 0910, 1401 matches trigger a HIGH-priority event_calendar draft with `status='draft'`, `recurrence='one_off'`, plus a `severity=warn` Telegram alert with the source URL.
- **Kalimati homepage-only** (FR-ING-4, Assumption A11): the adapter scrapes `kalimatimarket.gov.np` root, NOT `/price` which requires headless-browser rendering — documented failure mode if Kalimati rebuilds to SPA.

**Traceability.** FR-ING-1/2/3/4/5/6/7/8/9/10/11/12/13/14/15, NFR-RATE-1/2/3, NFR-OBS-3, NFR-PERF-3, US-1.1 through US-1.8, US-8.2.

---

### C.4: Extraction Agent

**Responsibility.** Convert raw ingested content (HTML/PDF/JSON in `articles` and S3) into structured, validated, species-disambiguated `price_facts` and `event_facts` via Claude Haiku 4.5 tool-calling. Enforce the Amomum-vs-Elettaria disambiguation rule (FR-EXT-2), grade normalisation against `grade_taxonomy` (FR-EXT-6), primary-source-id resolution to defeat single-source cascade inflation (FR-EXT-5), event_type classification (FR-EXT-3), `as_of_date` vs `article_published_date` separation with `stale_price_suspected` flag (FR-EXT-4).

**Public interface / API.**
- LangGraph node: `extract_facts_from_article(article_id) -> ExtractionResult`.
- Pydantic v2 tool schemas: `PriceFactTool`, `EventFactTool` (JSON-schema-enforced via Anthropic tool-use API — FR-EXT-1).
- Structured output rejection contract: any LLM response failing JSON-schema validation is rejected, logged with `trace_id`, and produces zero fact rows (US-2.5, FR-EXT-1).

**Internal collaborators.** Reads C.2 `articles` (from C.3), `grade_taxonomy` (for normalisation); writes C.2 `price_facts`, `event_facts`, `llm_calls`. Emits candidate ad-hoc events for the event calendar (`status='draft'`, consumed by C.7's review queue and C.5's draft-event routing per FR-EC-3, FR-HRG-3).

**External dependencies.**
- Anthropic API (Claude Haiku 4.5, `claude-haiku-4-5`) via Anthropic Python SDK ≥ 0.60 (NFR-MAINT-5).
- Prompt cache: 1-hour TTL block on the system prompt + tool schemas + grade taxonomy digest (~4–8k tokens) for ~90% cost savings on cached prefix (per research 03-§2.5).
- Langfuse SDK ≥ 3.x for OTLP tracing (NFR-OBS-1).

**State ownership.** Writes:
- `price_facts` — via `INSERT ... RETURNING price_fact_id`.
- `event_facts` — same pattern.
- `llm_calls` — one row per Haiku invocation with `phase='extract'`.
- `event_calendar` — draft rows with `status='draft'` for DGFT/quarantine/border keyword hits (FR-EC-3).
- Sets `sources_registry` review flags: `unknown_grade_encountered` (FR-EXT-6, US-2.3).

**Consumes.** `articles.raw_body` + `raw_snapshot_s3` (as tool-call context), `grade_taxonomy` (for grade normalisation lookup), Secrets Manager (Anthropic API key).

**Failure modes and recovery.**
- **JSON-schema validation failure** (US-2.5) → reject the LLM output, log the failure with `trace_id`, no fact rows written. On N schema failures in one run, mark `ingestion_runs.status='partial'` and increment a failure counter; 3 consecutive same-source extraction failures trigger a warn alert.
- **Amomum-vs-Elettaria contamination** (FR-EXT-2, US-2.2) → detected by unit test on a fixture set; runtime: any fact tagged `species='elettaria_cardamomum'` is excluded from every Nepal cardamom forecast's evidence array via query filter in C.6.
- **Anthropic API outage** → env-var switch `LLM_PROVIDER=bedrock` routes to Bedrock Claude endpoints with identical model IDs (NFR-AVAIL-3, US-10.5). Failover is post-MVP for automatic detection; manual toggle at MVP.
- **Anthropic rate-limit (429)** → `Retry-After` respected; exponential backoff up to 3 retries; on persistent 429 for > 10 min, halt the run and alert (Anthropic tier-limit is well above our expected traffic at MVP).
- **Prompt cache miss** → still functional but ~5–10× more expensive per call; cost alert (FR-ALERT-7) catches persistent misses.
- **Token budget exceeded** on a single extraction call → skip the article, log `error_message='token_budget_exceeded_on_extract'`, continue the run.

**Business rules encoded.**
- **Amomum-vs-Elettaria disambiguation rule** (FR-EXT-2, FR-FCST-11): explicit instruction in the system prompt (see §6.1); species tag applied at extraction time, not downstream.
- **Grade normalisation** (FR-EXT-6): source grade string → `grade_taxonomy.grade_code` lookup; unknown grade → `unknown_grade_encountered` review flag.
- **`as_of_date` vs `article_published_date`** (FR-EXT-4): if source specifies effective date, populate `as_of_date`; if not, NULL with `extraction_confidence ≤ 0.3`. Gap > 30 days → `stale_price_suspected=true`.
- **Primary source ID resolution** (FR-EXT-5): 5 articles quoting one FLCEN trader statement → single `primary_source_id`; corroboration count in C.6 uses `count(DISTINCT primary_source_id)`, capped at 1 per statement per day (FR-REC-4 enforcement, but detection starts here).
- **Never fabricate numbers** (FR-FCST-11 in prompt lineage): if source has no numeric price, extract qualitative event only (`event_type='trade_body_statement'`), not a fake price.
- **Haiku for extraction** (FR-EXT-7): model identifier hard-pinned to `claude-haiku-4-5` in this component; upgrading requires config change + backtest re-verification.
- **Event-type classification** (FR-EXT-3): every fact carries exactly one primary event_type from the enumerated set; multi-type events produce multiple fact rows.

**Traceability.** FR-EXT-1/2/3/4/5/6/7, FR-EC-3, FR-FCST-11 (prompt anti-confusion), FR-REC-4 (feeds detection), NFR-OBS-1, US-2.1/2.2/2.3/2.4/2.5/2.6/2.7.

---

### C.5: Reconciliation Agent

**Responsibility.** Nightly (and event-triggered) scan of the fact ledger for `(commodity, grade, market, as_of_date)` tuples with > 15% price divergence across sources (FR-REC-1). For each detected conflict, write a `conflicts` row, invoke Sonnet 4.6 to propose a resolution with rationale (FR-REC-2), and route anchor-grade conflicts within the 7-day forecast window to the human review queue (FR-REC-3, FR-HRG-4). Enforce the single-source cascade cap (FR-REC-4) so N articles quoting one primary source count as corroboration = 1.

**Public interface / API.**
- LangGraph nodes: `detect_conflicts(scan_window_days=7) -> [conflict_id]`, `propose_resolution(conflict_id) -> AiProposedResolution`.
- Postgres view `v_open_conflicts` for the review queue UI.

**Internal collaborators.** Reads C.2 `price_facts` (fact set to scan), `sources_registry` (tier weighting in AI proposal), `grade_taxonomy` (anchor grade check for routing); writes C.2 `conflicts`, `llm_calls`.

**External dependencies.** Anthropic API (Claude Sonnet 4.6, `claude-sonnet-4-6`) via Anthropic SDK; Langfuse SDK.

**State ownership.** Writes `conflicts` rows and `llm_calls` rows with `phase='reconcile'`. Advances `resolution_status`: `open` → `ai_proposed` → `pending_human` (if anchor + 7-day window) or `committed` (if non-anchor auto-commit per US-3.4).

**Consumes.** `price_facts` (all rows in scan window), `grade_taxonomy.anchor` flag, `event_calendar` (next-forecast-run window to determine "within 7 days of forecast run"), Anthropic key from Secrets Manager.

**Failure modes and recovery.**
- **AI proposal fails to populate within 1 hour** (US-3.2 acceptance): monitored by C.9; alert fires if `ai_proposed_resolution IS NULL AND created_at < NOW() - INTERVAL '1 hour'` on any open conflict.
- **AI rationale is generic / doesn't cite fact IDs** (Priya's frustration mode): guardrail — rationale must reference specific `price_fact_ids`; if the LLM output lacks fact IDs, retry once with a stronger constraint; if still generic, fall back to `action='rescind_to_human'` with a diagnostic note.
- **Anchor-grade conflict spam** (backtest scenario where every day has anchor-grade divergence): review-queue depth alarm at > 10 items for 48h (A9 detection); operator can bulk-approve or bulk-reject via US-7.3 Review Queue.
- **Sonnet API outage** → same NFR-AVAIL-3 Bedrock failover as C.4.
- **Silent auto-commit of a bad resolution** → mitigated by human-gate on anchor-grade + 7-day window (FR-REC-3); auto-committed non-anchor resolutions are visible in the Admin audit log for post-hoc review (US-3.4 acceptance).

**Business rules encoded.**
- **Material divergence threshold: > 15%** (FR-REC-1) — applied uniformly across all commodities at MVP. Per-commodity thresholds (e.g., 10% for cardamom, 20% for amriso) are an Open Design Question (§15) — resolvable in Functional Design after 30 days of live data.
- **Legitimate-difference categories** the Sonnet prompt must recognise (see §6.2): formal vs informal trade; different measurement basis (kg vs maund vs quintal); different market (Birtamod vs Siliguri); stale vs fresh.
- **Never silently pick a winner** — every `ai_proposed_resolution` must include `action` + `chosen_fact_id` (nullable if action=`reject_both`) + `rationale` citing fact IDs (§6.2, US-3.2).
- **Anchor-grade routing** (FR-REC-3, FR-HRG-4): if `commodity_anchor_grade AND (as_of_date within 7 days of next scheduled forecast run)` → `resolution_status='pending_human'`; otherwise auto-commit after 1 hour.
- **Cascade cap** (FR-REC-4): during resolution, corroboration count uses `COUNT(DISTINCT primary_source_id)`; N cited articles of the same primary source count as 1.

**Traceability.** FR-REC-1/2/3/4, FR-HRG-4, NFR-OBS-1, US-3.1/3.2/3.3/3.4, US-7.5 (Conflicts Panel UX).

---

### C.6: Forecasting Agent

**Responsibility.** Produce evidence-linked directional forecasts on 1w and 2w horizons for Cardamom Bold/Jumbo Jet/Ordinary and Ginger Fresh/Dried A, plus monthly seasonal outlooks for Amriso. Implements the four-layer hybrid from research §3 (rule engine + LLM reasoning + seasonal-naive baseline + reconciliation), the five-subscore weighted geometric-mean confidence formula (FR-FCST-7), the adversarial second-pass (FR-FCST-12), the staleness gate (FR-FCST-9), the defer-to-baseline gate (FR-FCST-6), grade anchor-and-spread derivation (FR-FCST-10), the token budget kill (NFR-COST-3), and the routing of HIGH-confidence forecasts to the human review queue (FR-HRG-1).

**Public interface / API.**
- LangGraph subgraph `generate_forecast(commodity, grade, horizon, as_of_date) -> Forecast`.
- Rule engine `rule_engine.evaluate(facts, calendar_events, commodity) -> [RuleMatch]` — deterministic, versioned.
- Confidence formula `confidence_score(freshness, corroboration, conflict_penalty, analogue_backtest, layer_agreement) -> float`.
- Adversarial pass `adversarial_reason(forecast) -> CounterArgument` — Sonnet second call.
- FastAPI-facing view: `forecast_store.latest_by(commodity, grade, horizon) -> Forecast`.

**Internal collaborators.** Reads C.2 `price_facts`, `event_calendar`, `grade_taxonomy`, `sources_registry`, `forecasts` (for baseline computation); writes C.2 `forecasts`, `llm_calls`; enqueues to C.7 (Review Queue) for HIGH/conflict-flagged forecasts.

**External dependencies.** Anthropic API (Claude Sonnet 4.6 for Layer B + adversarial); Langfuse SDK; deterministic Python for Layer A rules (no external dependency beyond `pyyaml` for rule definitions).

**State ownership.** Writes `forecasts` rows (one per `commodity × grade × horizon` per run) with all 4-layer outputs (`layer_a_output`, `layer_b_output`, `layer_c_baseline`, `layer_d_reconciled`), evidence_fact_ids array, adversarial_pass, reasoning, confidence, badge, review_status. Writes `llm_calls` for every Sonnet invocation with `phase='reason'` or `phase='adversarial'`.

**Consumes.**
- `price_facts` filtered by `(commodity, freshness window)` per FR-FCST-9 (Cardamom 7d, Ginger 5d, Amriso 30d Tier-1 lookback).
- `event_calendar` active in `[as_of_date, as_of_date + horizon_days]`.
- `grade_taxonomy` for anchor + spread ratios (FR-FCST-10).
- `sources_registry.source_tier` for source-tier weighting in the confidence formula.
- `backtest_runs` for the trailing 90-day rolling hit-rate used in FR-FCST-6 defer-to-baseline decision.

**Failure modes and recovery.**
- **Fewer than 3 evidence facts available** (FR-FCST-4) → forecast is auto-rejected at the write endpoint; a tombstone row is written with `direction=FLAT`, `suppressed_reason='insufficient_evidence'`.
- **Tier-1 staleness** (FR-FCST-9) → forecast emits FLAT with `suppressed_reason='tier1_stale'`; no LLM call is made (cost saving).
- **Token budget exceeded** (NFR-COST-3, US-9.3) → run aborts mid-forecast; FLAT tombstone with `suppressed_reason='token_budget_exceeded'`.
- **Layer A + B cannot beat Layer C baseline on trailing 90-day backtest** (FR-FCST-6) → FLAT with `suppressed_reason='system_defers_to_baseline'`.
- **Layer A vs Layer B disagreement** → `conflict_flag=true`, confidence penalised (per research §3.4), routed to human review regardless of confidence badge (FR-HRG-2).
- **Adversarial pass finds materially compelling counter-argument** (FR-FCST-12) → confidence downgraded by 0.15; may drop below HIGH threshold and skip review queue.
- **Anthropic outage** → Bedrock failover per NFR-AVAIL-3.

**Business rules encoded.**
- **Publish only 1w and 2w directional forecasts** (FR-FCST-2); no 3-month directional; seasonal outlook allowed as narrative only. Amriso: seasonal only (FR-FCST-3).
- **Evidence array ≥ 3 fact IDs, all with `observed_at ≤ generated_at`** (FR-FCST-4).
- **Confidence formula** (FR-FCST-7): weighted geometric mean of `freshness_score` (weight 0.30), `corroboration_score` (0.25), `conflict_penalty_score` (0.15), `analogue_backtest_score` (0.15), `layer_agreement_score` (0.15). Geometric mean ensures any single-factor collapse drags confidence down materially (Priya's trust anchor per US-4.5).
- **Publishing thresholds** (FR-FCST-8): ≥ 0.75 HIGH (alert-eligible, review-gated); 0.55–0.75 MEDIUM; 0.40–0.55 LOW; < 0.40 DEFERRED (emit FLAT).
- **Grade anchor-and-spread** (FR-FCST-10): Cardamom anchor Bold → Jumbo Jet 0.93× ± 3%, Ordinary 0.87× ± 4%; Ginger anchor Dried A. Derived rows tagged `derivation='anchor_and_spread'`.
- **Anti-confusion prompt clause** (FR-FCST-11): "Nepal's large cardamom is Amomum subulatum. It is NOT small green cardamom (Elettaria)." — embedded in Layer B system prompt (see §6.3).
- **Adversarial second-pass** on confidence ≥ 0.6 (FR-FCST-12): counter-argument stored in `adversarial_pass` JSONB; if reconciler judges counter-argument "materially compelling", confidence -= 0.15.
- **Structural rules from research 04-§3.1** (~25 rules v0): India-side leads Nepal-side; quarantine event → DOWN SHARP 20–40% in 2–4 weeks for ginger; Ramadan T-30 → cardamom UP SLIGHT-MODERATE; harvest calendar effects (see §6.3 prompt contract).
- **Direction ∈ {UP, FLAT, DOWN}, magnitude_band ∈ {SLIGHT, MODERATE, SHARP, CRISIS}** — never fake-precise price numbers.
- **Route to review queue** (FR-HRG-1): confidence ≥ 0.75 → `review_status='pending_review'`. Also (FR-HRG-2): `conflict_flag=true` → always review, regardless of confidence.

**Traceability.** FR-FCST-1/2/3/4/5/6/7/8/9/10/11/12, FR-HRG-1/2, NFR-COST-3, NFR-PERF-1, NFR-OBS-2, US-4.1 through US-4.8.

---

### C.7: Backtest Harness

**Responsibility.** Point-in-time replay engine that reruns the forecasting agent against the 12 historical shock events (Requirements §2.6, E1–E12) with strict `observed_at < D AND ingested_at < D` filtering (FR-BT-2), an automated leakage-diff test, per-event scoring (directional_hit, lead_time_days, magnitude_in_band, Brier, McNemar p-value; FR-BT-4), aggregate hit-rate reporting, per-event Markdown+JSON reports persisted to S3 and `backtest_runs`, and a GitHub Actions CI job that fails on > 5pp regression vs the last committed baseline (FR-BT-5).

**Public interface / API.**
- CLI: `python -m nepricer.backtest run --event E1..E12 --as-of-model-version <hash>`.
- CLI: `python -m nepricer.backtest leakage-diff` — the automated point-in-time integrity test.
- FastAPI endpoint (read-only): `GET /backtest/latest`, `POST /backtest/run` (manual trigger, admin-only).
- GitHub Actions job spec: on every PR that touches `nepricer/forecasting/*` or `nepricer/prompts/*`, run the full 12-event backtest and compare aggregate hit-rate to the baseline stored in `.backtest-baseline.json`.

**Internal collaborators.** Consumes C.2 (`price_facts`, `event_calendar`, `grade_taxonomy` all with time-gated queries), C.6 (calls `generate_forecast` as the function under test but with `as_of_date=event_date - 1 day` and forced point-in-time fact retrieval). Writes C.2 `backtest_runs` and S3 `nepricer-backtest-reports/`.

**External dependencies.** Same as C.6 (Anthropic API for the LLM under test); no new external dependencies. `scipy` 1.13.x for McNemar p-value and Brier score computation.

**State ownership.** Writes `backtest_runs` (one row per event per run) and S3 `nepricer-backtest-reports/{run_id}/{event_id}.{md,json}`.

**Consumes.** `price_facts` filtered by `observed_at < D AND ingested_at < D`; historical shock scenario data curated manually (annotated actual direction, magnitude, source citations for each of E1–E12 per Requirements §2.6 table); `event_calendar` filtered by `effective_at < D` (rule-version pinning per FR-BT-3).

**Failure modes and recovery.**
- **Aggregate hit-rate below 55%** (Sprint 5 hard gate, workflow-plan §4) → CI job fails; forecast layer is not trustworthy; must be tuned before Sprints 6/7 open. This is expected friction — the "trust gate for the entire system".
- **Leakage-diff test fails** (running same event with and without the time-gate produces identical output → time-gate is broken): CI job fails hard; deploy blocked; must be fixed before any release.
- **Historical fact data insufficient for an event** (2016 ginger crash date is contested, per workflow-plan DR risk) → event scored as "insufficient_data" not counted toward aggregate; documented uncertainty in report.
- **CI cost overrun** (Sprint 5 backtest re-runs Layer B on 12 events × iterations = potentially 100+ Sonnet calls, DR3): mitigated by cached-facts flag (backtest queries the fact store point-in-time, but LLM prompts are still evaluated; cache-key on `(event_id, prompt_template_version, rule_set_hash)` prevents re-runs of identical inputs).
- **Rule versioning drift** (FR-BT-3): rules filtered by `effective_at < event_date AND (superseded_at IS NULL OR superseded_at > event_date)`; unit-tested with a rule-version query fixture.

**Business rules encoded.**
- **12-event fixture set** (FR-BT-1, §2.6 table): E1–E12 with dated events, commodity, and annotated actual direction/magnitude/lead-time-of-actual-move.
- **Strict less-than time-gate** (FR-BT-2, FR-FS-4): every backtest query enforces `observed_at < D AND ingested_at < D`; the leakage-diff test asserts that running the same event with vs without the gate produces materially different outputs.
- **Six metrics per event** (FR-BT-4): directional_hit (bool), lead_time_days, false_positive_count, magnitude_in_band (bool), Brier_score, McNemar_p_value_vs_seasonal_naive.
- **Regression threshold: 5 percentage points** (FR-BT-5): CI job fails if aggregate hit-rate drops > 5pp vs `.backtest-baseline.json`.
- **Held-out event subset** (Requirements §11 R8 mitigation): E5, E7 flagged in fixture data as "held-out" — NOT used for rule tuning during MVP; separate hit-rate reported for held-out subset.
- **Backtest report persistence** (FR-BT-6): every run writes to `backtest_runs` + S3; report is retrievable 12+ months later (Fatima post-MVP requirement).

**Traceability.** FR-BT-1/2/3/4/5/6, FR-FS-4, US-6.1/6.2/6.3, workflow-plan G-U7 (hard gate).

---

### C.8: Dashboard and API

**Responsibility.** Deliver the trader/analyst/admin UX per the 9 must-have views (FR-DASH-2..9) plus admin surfaces (FR-ADMIN-1..5); expose typed JSON REST endpoints from FastAPI; enforce authenticated access via Cloudflare Access (MVP) or Cognito Hosted UI (production); implement the Review Queue single-action approve/reject/edit UX (FR-HRG-5); render forecast cards, evidence-chain expanders, staleness banners, conflicts panels, grade views, backtest results, event calendar editor, source registry, LLM cost dashboard, and human review actions log.

**Public interface / API.** Full REST surface in §10 below. Next.js 15 app-router pages: `/`, `/forecasts/[commodity]/[grade]`, `/facts`, `/conflicts`, `/events`, `/backtest`, `/review-queue`, `/admin/sources`, `/admin/costs`, `/admin/audit-log`.

**Internal collaborators.** Reads all C.2 tables; writes C.2 `human_review_actions` (audit log), `forecasts.review_status` transitions, `conflicts.resolution_status` transitions, `event_calendar` (curator edits); triggers C.7 (`POST /backtest/run`); triggers C.9 (alert on HIGH published forecast).

**External dependencies.**
- Next.js 15 (app router, React 19); Node.js 20.x runtime.
- FastAPI 0.114.x + Pydantic v2; Python 3.12.
- Auth at MVP: Cloudflare Access (JWT validated by FastAPI middleware).
- Chart rendering: Recharts 2.13.x (client-side) for the Forecast Timeline.

**State ownership.** Writes `human_review_actions` (audit log per FR-ADMIN-3), transitions `forecasts.review_status`, transitions `conflicts.resolution_status`, edits `event_calendar` (new rows with `supersedes=<old_id>` per FR-EC-4), edits `sources_registry.enabled` (per US-10.1).

**Consumes.** Every read view listed above; Secrets Manager for the Cloudflare Access JWT verification key.

**Failure modes and recovery.**
- **Cloudflare Tunnel disconnect** → dashboard unreachable; alarm fires; documented fallback: `cdk deploy` an ALB with a temp public-IP allowlist for the operator's IP.
- **Next.js SSR error** → error boundary renders a diagnostic card, not a blank page; error logged to CloudWatch.
- **Slow query on Fact Store** → indexes per §7; p95 page load ≤ 3s enforced by NFR-PERF-2; slow queries logged to Postgres `pg_stat_statements` and surfaced in Admin.
- **Session expiry** during a review action → the action is idempotent (same forecast_id + action = no-op on second submit); UI reprompts for re-auth.
- **Auth bypass attempt** → FastAPI middleware rejects any request lacking a valid Cloudflare Access JWT; HTTP 401.

**Business rules encoded.**
- **Every published forecast is human-inspectable end-to-end** (US-7.1): forecast card → evidence chain → fact row → raw S3 snapshot in one click.
- **Review Queue single-action UX** (FR-HRG-5, US-7.3): Approve / Reject / Edit-and-Approve completes in one round-trip; audit-log row written.
- **Rejected forecasts show the previous approved forecast**, not the rejected one (US-4.7 acceptance).
- **Event calendar edits create `supersedes` rows** (FR-EC-4), never in-place update.
- **Grade View flags derived grades outside ±band** (US-7.6, FR-FCST-10): Jumbo Jet outside 0.93 ± 0.03 flagged visually.
- **Staleness Panel** (US-7.4, FR-DASH-5): red highlight if days-since-last-Tier-1 > threshold per commodity.
- **Auth-required on every path except `/health`** (FR-DASH-10, US-7.9).

**Traceability.** FR-DASH-1/2/3/4/5/6/7/8/9/10, FR-HRG-5, FR-ADMIN-1/2/3/4/5, FR-EC-3/4, US-7.1 through US-7.9, US-10.1/10.2/10.3/10.4/10.6, NFR-PERF-2, NFR-SEC-3.

---

### C.9: Alerting and Ops

**Responsibility.** Operational surface — CloudWatch alarms mapped to the 7 alert types (FR-ALERT-1..7); Telegram Bot delivery with SNS→email fallback; kill-switch config flag that halts scheduled runs; LLM cost dashboard (Langfuse embed); secrets rotation UI hook (FR-ADMIN-4); ops runbook (≤ 5 pages, NFR-MAINT-1).

**Public interface / API.**
- Alert dispatcher: `alert(severity, alert_type, message, deep_link) -> bool`.
- Kill-switch: SSM parameter `/nepricer/kill-switch/scheduler` (bool). Worker checks on every SQS long-poll.
- FastAPI-facing admin endpoints: `GET /ops/costs?from=&to=`, admin actions in the Dashboard.
- SNS topic `nepricer-alerts` with Telegram Bot subscriber (Lambda relay) and email subscriber.

**Internal collaborators.** Reads C.2 (`llm_calls`, `ingestion_runs`, `human_review_actions`); consumed by C.3 (ingestion failure alerts), C.5 (review queue depth alert), C.6 (published-HIGH-forecast alert); wired by C.1 (CloudWatch alarms, SNS topics, Secrets rotation Lambda).

**External dependencies.** Telegram Bot API (via `python-telegram-bot` 21.x); AWS SNS; Langfuse (self-hosted on API Fargate task at MVP with SQLite backend; migration path to Langfuse Cloud Hobby free tier documented).

**State ownership.** No new tables; consumes `llm_calls`, `ingestion_runs`, `conflicts`, `forecasts`, `human_review_actions`. Writes CloudWatch metrics: `LLMCostPerDay`, `IngestionSuccessRate`, `DLQDepth`, `ReviewQueueDepth`, `ForecastPublishRate`, `StalenessDays` (per commodity).

**Consumes.** All observability tables + Secrets Manager for Telegram bot token.

**Failure modes and recovery.**
- **Telegram API unreachable** (rare but documented) → SNS→email fallback fires automatically (FR-ALERT-1 acceptance).
- **Alert-fatigue prevention** (Rajesh's frustration mode): per-alert-type dedup within 24 hours; correlated alerts collapse (source-dark → staleness → forecast-FLAT is one correlated alert, not three).
- **Kill-switch stuck ON** → operator resets via SSM console or CLI; documented in ops runbook.
- **Langfuse OOM** on Fargate task (SQLite backend growing) → alarm on Langfuse container memory > 80%; migration to Langfuse Cloud Hobby is the documented recovery path.
- **Cost alert false-positive** on backtest re-run days: mitigation — daily $8 threshold is per-day; backtest runs are scheduled off-peak with a documented cost expectation; alert message includes a link to the cost breakdown so the operator can whitelist a day.

**Business rules encoded.**
- **Seven alert types** (FR-ALERT-1..7): (1) HIGH forecast published, info; (2) staleness, warn; (3) ingestion failure 3-consecutive, critical; (4) INR/NPR peg break, critical; (5) DGFT-notice match, warn; (6) LLM cost overrun > $8/day, warn; (7) HIGH-badge-published alerts include forecast card deep link.
- **Telegram-first, SNS-email fallback** (FR-ALERT-1).
- **Dedup within 24 hours per alert type** to prevent fatigue.
- **Kill-switch halts scheduled worker runs** but not the API/dashboard (US-9.4).
- **CloudWatch metrics** for all NFR-OBS-4 items.
- **Ops runbook ≤ 5 pages** (NFR-MAINT-1) — kept in `aidlc-docs/construction/build-and-test/ops-runbook.md`.

**Traceability.** FR-ALERT-1/2/3/4/5/6/7, FR-ADMIN-3/4/5, NFR-OBS-1/2/3/4, NFR-MAINT-1, US-8.1 through US-8.5, US-9.1/9.2/9.3/9.4, US-10.4.

---

## 4. Data Flow: End-to-End Forecast Generation

Trace of a canonical daily forecast run: EventBridge triggers a scheduled Spices Board fetch at 07:00 UTC, and a Bold Cardamom 1-week forecast eventually appears on the dashboard with a `pending_review` flag.

**Step 1 — EventBridge Scheduler cron fires (07:00 UTC).**
- Emits an SQS message to `nepricer-ingest-main`: `{source_id: 42, source_slug: 'spices_board_large_cardamom', run_type: 'scheduled', triggered_at: '2026-07-04T07:00:00Z'}`.
- CloudWatch metric `SchedulerFireCount` +1.

**Step 2 — Fargate worker (C.3) long-poll dequeues.**
- Correlation ID `corr_id = uuid4()` assigned; propagates through every downstream log line.
- LangGraph run started via `worker.start(source_id=42, corr_id)`; a checkpoint row is written to Postgres (`langgraph_checkpoints` table via LangGraph's Postgres checkpointer).

**Step 3 — Ingestion fetch node (C.3).**
- Reads `sources_registry` row 42: `rate_limit_rps=0.5`, `poll_frequency='daily'`, `enabled=true`, `robots_txt_ok=true`.
- Acquires `aiolimiter` token for `indianspices.com` domain.
- `httpx.AsyncClient` GET with User-Agent `himalayan-arb/1.0 (contact: ops@nepricer.example.com)`.
- Response body SHA-256 hashed → S3 PUT `2026/07/04/spices_board_large_cardamom/{sha256}.html` (immutable).
- DB write 1: `INSERT INTO ingestion_runs (run_id, source_id, started_at, status, ...) VALUES (...)` with `status='in_progress'`.
- DB write 2: `INSERT INTO articles (article_id, source_id, raw_snapshot_s3, url, fetched_at, ...) VALUES (...)` — one row per fetched auction table page.

**Step 4 — Ingestion node completes.**
- DB write 3: `UPDATE ingestion_runs SET finished_at=NOW(), status='success', rows_ingested=N, bytes_fetched=M WHERE run_id=...`.
- `sources_registry.last_success_at = NOW()`.
- Extraction message enqueued: SQS `nepricer-extract-queue` with `{article_id, corr_id, phase: 'extract'}`.

**Step 5 — Extraction node (C.4) dequeues.**
- Loads `grade_taxonomy` (cache-hit likely; refreshed hourly).
- Constructs prompt: system prompt (cached prefix ~4k tokens; TTL 1h) + tool schema + article body.
- **LLM call 1 (Haiku 4.5, `phase=extract`)**: tool-call returns JSON with 3 `price_fact` candidates (Bold, Jumbo Jet, Ordinary auction prices) for date 2026-07-03 at Singtam.
- Pydantic v2 validation runs on each candidate; passes.
- Guardrail check: `species` field — none of the extracted rows mention Kerala/Kochi/AGEB/small green → all tagged `species='amomum_subulatum'`. **FR-EXT-2 pass.**
- Guardrail check: grade lookup — 'Bold' → `CARD_BOLD`; 'Jumbo Jet' → `CARD_JUMBO`; 'Ordinary' → `CARD_ORDINARY`. **FR-EXT-6 pass.**
- DB write 4: 3× `INSERT INTO price_facts` (append-only) with `observed_at=NOW()`, `ingested_at=NOW()`, `as_of_date='2026-07-03'`.
- DB write 5: `INSERT INTO llm_calls (call_id, trace_id, model='claude-haiku-4-5', phase='extract', input_tokens=..., output_tokens=..., cost_usd=..., called_by_run_id=<run_id>, ...)`. Langfuse OTLP export mirrors the row.

**Step 6 — Reconciliation node (C.5) triggered.**
- On completion of any extraction batch, a reconciliation scan is enqueued for `(commodity=large_cardamom, scan_window_days=7)`.
- SQL query: `SELECT ...` finds one candidate conflict — Birtamod Nepal-side quote at Rs 2,350/kg (yesterday's Kathmandu Post) vs Siliguri Rs 2,150/kg (Spices Board today). Divergence 9.3% — below the 15% threshold. No conflict row written.
- If it had been > 15%, DB write 6 would be `INSERT INTO conflicts`; then **LLM call 2 (Sonnet 4.6, `phase='reconcile'`)** would propose a resolution.

**Step 7 — Forecast trigger.**
- EventBridge cron at 08:00 UTC fires daily forecast run for `(large_cardamom, CARD_BOLD, horizon in [1w, 2w])`.
- LangGraph subgraph `generate_forecast` starts; checkpoint row written.

**Step 8 — Forecast Layer A (Rule Engine) (C.6).**
- Loads active `event_calendar` rows for window `[2026-07-04, 2026-07-18]`: Ramadan T-30 lead (fires because Ramadan 2027 = 2027-02-17, so T-30 = 2027-01-18 — outside window; rule does NOT fire); cardamom harvest (Sep–Nov — outside window; does not fire); Indian wedding-season demand pulse (active mid-July — fires with weak signal).
- Loads recent `price_facts` (last 14 days, Tier-1 only, freshness gate check: most recent Tier-1 = today → PASS staleness gate).
- Evaluates ~25 rules from research 04-§3.1; matches: `R-CAR-WEDDING-DEMAND` (weak UP signal).
- Layer A output: `direction=UP`, `magnitude_band=SLIGHT`, `confidence_prior=0.45`, `rules_fired=['R-CAR-WEDDING-DEMAND']`.

**Step 9 — Forecast Layer C (Baseline).**
- Seasonal-naive: last-year same-week Bold Cardamom Siliguri price direction = UP MODERATE. Baseline direction = UP.

**Step 10 — Forecast Layer B (Sonnet Reasoning) (C.6).**
- Prompt assembled: system prompt with anti-confusion clause (cached prefix ~6k tokens; TTL 1h), recent facts (last 14 days, ~15 rows), Layer A stance, Layer C baseline hint, calendar events, RAG-retrieved analogues (keyword-filtered at MVP; embedding-based post-MVP).
- **Token budget check**: cumulative for this forecast run so far = 2,200 tokens. Budget = 40,000. Proceed.
- **LLM call 3 (Sonnet 4.6, `phase='reason'`)**: outputs JSON `{direction: UP, magnitude_band: SLIGHT, confidence: 0.58, evidence_fact_ids: [fact1, fact2, fact3, fact4], reasoning: '...', conflict_flag: false}`.
- Pydantic validation: passes. Evidence array count = 4 ≥ 3 (FR-FCST-4 pass). All fact IDs verified in `price_facts` with `observed_at ≤ generated_at`.
- Layer B output stored.
- DB write 7: `INSERT INTO llm_calls (phase='reason', ...)`.

**Step 11 — Adversarial second-pass (FR-FCST-12).**
- Confidence 0.58 < 0.6 → adversarial pass **skipped** (threshold is ≥ 0.6). Move on.
- (In a HIGH-confidence case, LLM call 4 with `phase='adversarial'` would fire; counter-argument stored; if compelling, confidence -= 0.15.)

**Step 12 — Layer D reconciliation.**
- Layer A (UP SLIGHT, 0.45) + Layer B (UP SLIGHT, 0.58) + Layer C (UP baseline) all agree → `conflict_flag=false`.
- Combined confidence via geometric mean of subscores (`freshness_score=0.85`, `corroboration_score=0.5` (4 facts, 3 distinct primary sources), `conflict_penalty_score=1.0`, `analogue_backtest_score=0.60`, `layer_agreement_score=1.0`) → confidence = 0.72.

**Step 13 — Defer-to-baseline check (FR-FCST-6).**
- Trailing 90-day rolling backtest for (Cardamom Bold, 1w): Layer A+B hit-rate 62% vs Layer C 51%. A+B beats C. Publish direction, don't defer.

**Step 14 — Route to review.**
- Confidence 0.72 < 0.75 (HIGH threshold) → badge = MEDIUM.
- `conflict_flag=false` → does NOT trigger FR-HRG-2 review gate.
- `review_status = 'auto_published'` (MEDIUM confidence auto-publishes; only HIGH gates by default).
- DB write 8: `INSERT INTO forecasts` with all Layer A/B/C/D outputs, evidence, confidence 0.72, badge MEDIUM, review_status='auto_published'.

**Step 15 — Alerting (C.9).**
- MEDIUM-badge auto-published forecast does NOT trigger FR-ALERT-4 (HIGH-only). No Telegram fires.
- CloudWatch metric `ForecastPublishRate` +1.
- Langfuse trace closed with total cost aggregation.

**Step 16 — Dashboard read (C.8).**
- Rajesh opens `/forecasts/large_cardamom/CARD_BOLD` at 09:15 UTC.
- Next.js SSR renders the Forecast Timeline tile → `GET /forecasts?commodity=large_cardamom&grade=CARD_BOLD&horizon=1w` returns the row.
- Evidence chain expander → `GET /forecasts/{id}` returns full detail including `evidence_fact_ids`; each fact ID resolves via `GET /facts/{fact_id}` returning the raw_snapshot_s3 URL.
- One-click drill: signed S3 URL returns the original Spices Board HTML from Step 3.

**Step 17 — HIGH-confidence variant (counterfactual).**
- If Step 12 had yielded confidence 0.78 (HIGH), Step 14 would set `review_status='pending_review'` (FR-HRG-1). The tile would NOT be visible to the trader view. Priya would see it in Review Queue, drill evidence, click Approve. Then `review_status='auto_published'`; Telegram alert fires (FR-ALERT-4) with the deep link; Rajesh's phone lights up.

**Total DB writes on the happy path: 8 rows.** Total LLM calls: 3 (Haiku extract + Sonnet reason; adversarial skipped at confidence 0.58). Cost: ~$0.08 (Haiku extract $0.007 + Sonnet reason $0.075). Well under the daily $8 budget.

**Guardrail checks performed:**
1. Amomum-vs-Elettaria disambiguation (extraction).
2. Grade taxonomy resolution (extraction).
3. JSON schema validation on both LLM calls.
4. Tier-1 staleness gate.
5. Token budget check.
6. Evidence array count ≥ 3 (FR-FCST-4).
7. All evidence fact IDs have `observed_at ≤ generated_at`.
8. Defer-to-baseline check on 90-day rolling.
9. Layer A vs Layer B agreement check (conflict_flag).
10. Confidence badge threshold routing.
11. HIGH-badge review-gate routing (skipped in this trace at MEDIUM confidence).
12. FR-HRG-2 conflict-flag review-gate routing (skipped — conflict_flag=false).

---

## 5. Key Sequence Diagrams (ASCII, validated)

All diagrams use only basic ASCII per `common/ascii-diagram-standards.md`.

### 5.1 Sequence 1 — Daily ingestion to extraction to fact-store

```
EventBridge   SQS         C.3 Fetch     S3 raw       Postgres     C.4 Extract   Anthropic
Scheduler                 Worker        snapshots    (fact store)  Node          (Haiku 4.5)
    |            |            |             |             |             |             |
    |--cron----->|            |             |             |             |             |
    |            |--dispatch->|             |             |             |             |
    |            |            |--GET src--->|             |             |             |
    |            |            |<--------200 (raw HTML)   |             |             |
    |            |            |--PUT hash-->|             |             |             |
    |            |            |             |--S3 URI--->|             |             |
    |            |            |--INSERT article-------------->         |             |
    |            |            |--INSERT ingestion_run------->          |             |
    |            |--enqueue-->|             |             |             |             |
    |            |            |             |             |            |--dequeue--->|
    |            |            |             |             |            |             |
    |            |            |             |             |            |--tool call->|
    |            |            |             |             |            |<--JSON tool response
    |            |            |             |             |            |--validate-->|
    |            |            |             |             |            |             |
    |            |            |             |             |<--INSERT price_facts (3x)|
    |            |            |             |             |<--INSERT llm_calls-------|
    |            |            |             |             |             |             |
```

### 5.2 Sequence 2 — Reconciliation run finds conflict → writes conflict row → alerts user

```
Cron trigger   C.5 Detect      Postgres      C.5 Propose   Anthropic     Review Queue   Telegram
(nightly)      Conflicts       (facts +      Resolution    (Sonnet 4.6)  (Postgres      (via C.9)
                               conflicts)                                  view)
    |              |               |               |             |              |             |
    |------------->|               |               |             |              |             |
    |              |--SELECT facts>|               |             |              |             |
    |              |<--rows--------|               |             |              |             |
    |              |--detect > 15% divergence-->   |             |              |             |
    |              |--INSERT conflict row (status=open)-->       |             |              |
    |              |               |               |             |              |             |
    |              |--enqueue----->|               |             |              |             |
    |              |               |               |<--dequeue---|             |              |
    |              |               |               |--build prompt------------->|             |
    |              |               |               |             |<-cited fact IDs           |
    |              |               |               |             |------------->|             |
    |              |               |               |<--INSERT llm_calls (phase=reconcile)     |
    |              |               |<--UPDATE conflict (ai_proposed_resolution)               |
    |              |               |<--UPDATE conflict status=ai_proposed                     |
    |              |               |               |             |              |             |
    |              |    IF anchor grade AND as_of within 7d of next forecast:                 |
    |              |               |<--UPDATE conflict status=pending_human                   |
    |              |               |               |             |              |             |
    |              |               |    IF review-queue-depth alert triggers:                 |
    |              |               |               |             |              |--alert--->  |
    |              |               |               |             |              |             |
```

### 5.3 Sequence 3 — Forecast generation (facts + calendar + rules → LLM → confidence → review queue)

```
Cron       C.6 Forecast    Postgres        Rule Engine    Anthropic       Review Queue    C.9 Alert
trigger    subgraph        (facts,         (Layer A)      (Sonnet 4.6)                    Dispatcher
                           calendar,
                           baselines)
   |            |               |               |             |               |              |
   |----------->|               |               |             |               |              |
   |            |--staleness gate check-->      |             |               |              |
   |            |               |               |             |               |              |
   |            |--load fresh facts ---->       |             |               |              |
   |            |<--rows--------|               |             |               |              |
   |            |--load active calendar events->|             |               |              |
   |            |<--rows--------|               |             |               |              |
   |            |--Layer A eval------>          |             |               |              |
   |            |<--{direction, rules_fired}    |             |               |              |
   |            |--Layer C baseline compute --->|             |               |              |
   |            |<--{baseline direction}        |             |               |              |
   |            |               |               |             |               |              |
   |            |--Layer B LLM call (Sonnet reason)---------->|               |              |
   |            |               |               |             |<--counter-arg |              |
   |            |<---------------- {direction, confidence, evidence_fact_ids, reasoning}     |
   |            |               |               |             |               |              |
   |            |    IF confidence >= 0.6: adversarial pass                                   |
   |            |               |               |             |<--LLM call 4->|              |
   |            |               |               |             |               |              |
   |            |--Layer D reconcile: geometric mean confidence formula                       |
   |            |--defer-to-baseline check (90d rolling) ---->|              |              |
   |            |               |               |             |               |              |
   |            |--INSERT forecast row ---->    |             |               |              |
   |            |               |               |             |               |              |
   |            |    IF confidence >= 0.75 OR conflict_flag=true:                             |
   |            |--UPDATE review_status=pending_review-->     |              |              |
   |            |               |               |             |               |----enqueue-->|
   |            |               |               |             |               |              |
   |            |    ELSE:                                                                     |
   |            |--UPDATE review_status=auto_published-->                    |              |
   |            |               |               |             |               |              |
   |            |    IF badge=HIGH AND status=auto_published:                                 |
   |            |               |               |             |               |--Telegram--->|
```

### 5.4 Sequence 4 — Backtest replay (point-in-time snapshot → rerun forecast agent → score)

```
Backtest CLI   C.7 Harness    Postgres         C.6 Forecast   Anthropic   S3 report    backtest_runs
or CI trigger                 (PIT-filtered    (function      (Sonnet)    bucket       table
                              query)           under test)
     |               |             |                 |             |            |             |
     |-------------->|             |                 |             |            |             |
     |               |             |                 |             |            |             |
     |     FOR event_id IN [E1..E12]:                |             |            |             |
     |               |--load event fixture (event_date, actual direction, magnitude, sources) |
     |               |             |                 |             |            |             |
     |               |--PIT query: facts with observed_at<D AND ingested_at<D-->             |
     |               |<--rows------|                 |             |            |             |
     |               |--PIT query: event_calendar with effective_at<D-->        |             |
     |               |<--rows------|                 |             |            |             |
     |               |--PIT query: rules with effective_at<D-->    |             |            |
     |               |<--rules-----|                 |             |            |             |
     |               |                                                                        |
     |               |--call generate_forecast(as_of=D-1, forced_pit=true)---->|              |
     |               |                                              |            |             |
     |               |             |                 |             |<--LLM calls-|             |
     |               |             |                 |<--forecast (direction, magnitude)      |
     |               |<-----------------------------------|         |            |             |
     |               |                                                                        |
     |               |--score: directional_hit? magnitude_in_band? lead_time_days? Brier?     |
     |               |         McNemar p_value vs seasonal_naive                              |
     |               |                                                                        |
     |               |--write per-event report (.md + .json)------->|            |             |
     |               |--INSERT into backtest_runs -------->         |            |             |
     |               |             |                 |             |            |             |
     |               |                                                                        |
     |     END FOR                                                                            |
     |               |                                                                        |
     |               |--leakage-diff test: rerun E9 with and without time-gate; assert diff  |
     |               |                                                                        |
     |               |--aggregate hit-rate; compare to baseline in .backtest-baseline.json   |
     |               |    IF regression > 5pp: CI FAIL                                        |
     |<--result------|                                                                        |
```

### 5.5 Sequence 5 — Human review action (user marks reviewed → status changes → dashboard updates)

```
Priya          Next.js         FastAPI         Postgres       C.9 Alert        Telegram
(browser)      SSR page        endpoint        (forecasts +   Dispatcher
                                                audit log)
    |               |               |               |             |             |
    |--open /review-queue-------->  |               |             |             |
    |               |--GET /review-queue-->        |             |             |
    |               |               |--SELECT pending_review-->    |             |
    |               |               |<--rows--------|             |             |
    |               |<--JSON--------|               |             |             |
    |<--render list-|               |               |             |             |
    |               |               |               |             |             |
    |--click Approve on forecast_id=F1-->           |             |             |
    |               |--POST /forecasts/F1/review {action:approve, note}-->     |
    |               |               |--verify Cloudflare Access JWT           |
    |               |               |               |             |             |
    |               |               |--UPDATE forecast SET review_status=human_approved, reviewed_by=... , reviewed_at=NOW()
    |               |               |--INSERT human_review_actions (audit) ->  |
    |               |               |               |             |             |
    |               |               |    IF badge=HIGH AND status transitions to auto_published:
    |               |               |               |             |--Telegram-->|
    |               |               |               |             |             |
    |               |<--200 OK------|               |             |             |
    |               |--revalidate list-------------->|             |             |
    |<--updated list (F1 removed from pending)      |             |             |
```

---

## 6. Agent Prompt Contracts

Prompt CONTRACTS (structural requirements) only — final wording is deliberately left to Functional Design (per §15 Open Design Questions).

### 6.1 Extraction Agent System Prompt (Claude Haiku 4.5, phase=extract)

The extraction system prompt MUST contain the following blocks, in order, with cache markers on the STATIC prefix (system prompt + tool schema + grade taxonomy digest):

**Block A — Role and scope statement.**
"You extract structured price and event facts from raw articles about Nepal cash-crop trade (large cardamom, ginger, broom grass) between Nepal and India. You produce tool-calls conforming to the `PriceFactTool` and `EventFactTool` JSON schemas. Every field is validated."

**Block B — Amomum-vs-Elettaria disambiguation rule (mandatory, verbatim).**
"CRITICAL SPECIES RULE. Nepal's large cardamom is *Amomum subulatum* (also called black cardamom, Alaichi, and grown in Ilam, Panchthar, and Taplejung). It is NOT the same species as small green cardamom (*Elettaria cardamomum*), which is grown in Kerala, Karnataka, and Sri Lanka. If an article mentions Kochi, Kerala, MCX cardamom futures, AGEB grades, 7mm/8mm size, or 'small green cardamom', tag `species='elettaria_cardamomum'` and DO NOT emit a `price_fact` for Nepal cardamom based on that article. If species is genuinely ambiguous, tag `species='ambiguous'` and set `extraction_confidence ≤ 0.3`."

**Block C — Grade normalisation table (embedded reference).**
```
Nepal-side (country=NP, species=amomum_subulatum):
  Bold          -> CARD_BOLD          (anchor)
  Jumbo Jet     -> CARD_JUMBO         (0.93 x Bold, sigma 0.030)
  Ordinary      -> CARD_ORDINARY      (0.87 x Bold, sigma 0.040)
India-side (country=IN, species=amomum_subulatum):
  Badadana      -> CARD_BADADANA
  Chotadana     -> CARD_CHOTADANA
Ginger (country=NP, species=zingiber_officinale):
  Fresh / Kacho Aduwa    -> GIN_FRESH
  Dried A / Sutho        -> GIN_DRIED_A  (anchor)
Broom grass (country=NP, species=thysanolaena_maxima):
  Ungraded               -> AMR_UNGRADED (anchor)
```
- If a source uses an unrecognised grade string, emit `grade='unspecified'` (NOT null) and set the `unknown_grade_encountered` flag on the resulting row. **Grade NULL is reserved for genuinely ungraded commodities (amriso).**
- Do NOT map to the closest match if uncertain — emit `'unspecified'` and let the review-flag queue triage.

**Block D — Never-fabricate-numbers rule.**
"If the source has no numeric price, do NOT invent one. Emit an `event_fact` with `event_type ∈ {policy, border, disease, trade_body_statement, production_report, weather_anom, festival, harvest, monsoon, price_quote}` and qualitative content in `raw_snippet`. Never emit a `price_fact` without a numeric `price_value` sourced from the article."

**Block E — Date separation rule.**
"Populate `as_of_date` with the article's stated effective price date. If the article says 'prices this week' without a date, and it was published on 2026-07-04, `as_of_date = 2026-07-04` and `extraction_confidence ≤ 0.6`. If the article specifies no date at all, set `as_of_date = null` and `extraction_confidence ≤ 0.3`. Always populate `article_published_date` from the article's masthead date. If `article_published_date - as_of_date > 30 days`, set `stale_price_suspected = true`."

**Block F — Confidence tied to source tier and record type.**
"Base `extraction_confidence` on:
  - Source tier: Tier-1 (official/auction) 0.85–0.95; Tier-2 (trade body) 0.60–0.80; Tier-3 (news) 0.40–0.65; Tier-5 (aggregator/mirror) reduce by 0.10.
  - Record type: `official_auction_price` +0.05; `trader_quote` -0.10; `reporter_paraphrase` -0.15.
  - Cap at 0.95. A price quoted verbatim from a Spices Board daily bulletin can score 0.90; a trader quote in a news article caps at 0.65."

**Block G — Primary source ID resolution.**
"If the article quotes another primary source (e.g. 'according to FLCEN Chairman Deepak Nepal'), set `primary_source_id` to the ORIGINAL claim origin (FLCEN), not the article that reports it. This is essential to prevent cascade inflation. If the article IS the primary source (a Spices Board bulletin, a DGFT PDF), set `primary_source_id` to itself."

**Block H — Structured JSON output schema (tool definition).**
The tool `emit_price_fact` schema:
```json
{
  "type": "object",
  "properties": {
    "commodity": {"enum": ["large_cardamom", "ginger", "broom_grass"]},
    "species": {"enum": ["amomum_subulatum", "zingiber_officinale", "thysanolaena_maxima", "elettaria_cardamomum", "ambiguous"]},
    "grade": {"type": "string", "description": "grade_code from taxonomy or 'unspecified'"},
    "market": {"type": "string"},
    "market_country": {"enum": ["NP", "IN"]},
    "price_value": {"type": "number", "minimum": 0},
    "price_currency": {"enum": ["NPR", "INR", "USD"]},
    "price_unit": {"enum": ["kg", "quintal", "maund", "mann"]},
    "as_of_date": {"type": ["string", "null"], "format": "date"},
    "article_published_date": {"type": "string", "format": "date"},
    "primary_source_id_hint": {"type": "string", "description": "human-readable primary source, resolved to source_id later"},
    "raw_snippet": {"type": "string", "maxLength": 500},
    "extraction_confidence": {"type": "number", "minimum": 0, "maximum": 1},
    "stale_price_suspected": {"type": "boolean"}
  },
  "required": ["commodity", "species", "market", "price_value", "price_currency", "price_unit", "article_published_date", "extraction_confidence"]
}
```

**Block I — Worked example (few-shot, cached).**
Include one worked example each for: Spices Board daily auction row, Kathmandu Post trader quote article, DGFT notification PDF. Each example demonstrates species tag, grade normalisation, date separation, primary source resolution, and the "never fabricate" rule.

### 6.2 Reconciliation Agent System Prompt (Claude Sonnet 4.6, phase=reconcile)

The reconciliation system prompt MUST contain:

**Block A — Role.**
"You resolve conflicts in the `himalayan-arb` fact ledger. Each conflict is a set of ≥2 disputing `price_fact` rows for the same `(commodity, grade, market, as_of_date)` tuple that disagree by > 15% on price. Your job is to propose ONE of four actions: accept_a / accept_b / accept_both_with_wider_bounds / reject_both. You must cite specific `price_fact_id` values in your rationale — no generic wording."

**Block B — Definition of material difference.**
"Material difference thresholds:
  - Cardamom (all grades): > 10% same market same week is material.
  - Ginger: > 15% same market same week is material.
  - Amriso: > 20% same window is material (thin data, wider tolerance).
  - Across-market comparisons are NOT material differences — they may be genuine spread (Nepal-side Birtamod vs India-side Siliguri: Nepal typically higher by 5–15% because Nepal-side quotes are for cured/graded product per research 01-§1.2). Reject `conflict_flag=true` unless the market key matches."

**Block C — Categories of legitimate difference to consider (must be evaluated before proposing).**
"Before proposing a resolution, consider each of these legitimate difference categories:
  1. **Formal vs informal trade**: customs-recorded prices (formal) may differ from trader-quoted prices (informal) by 20–40% consistently. If one fact is customs-derived and the other is a trader quote, prefer `accept_both_with_wider_bounds` and note the divergence category.
  2. **Different measurement basis**: NPR/kg vs NPR/maund (1 maund ≈ 37.32 kg in Nepal; ≈ 40 kg in India — the difference IS a bug source). Normalise units before concluding a conflict.
  3. **Different market**: Birtamod vs Siliguri vs Kalimati are DIFFERENT markets with genuine spread; a 15%+ difference across markets is normal, not a conflict. Only same-market comparisons trigger conflict.
  4. **Stale vs fresh**: if one fact has `stale_price_suspected=true` and the other is fresh, prefer the fresh; but explicitly note the stale one in the rationale.
  5. **Different grade quoted as same grade**: sometimes 'Bold' loosely means 'top grade' when the actual grade is Jumbo Jet; check the raw_snippet."

**Block D — Never silently pick a winner.**
"You MUST NOT emit an `accept_a` or `accept_b` action without a rationale that cites specific fact IDs and explains WHY the chosen fact is more reliable. Rationale must be at least 40 words and must reference at least 2 fact IDs (the two being compared). Generic wording like 'Source A is more authoritative' without specific citation is REJECTED — the caller will retry with a stronger constraint."

**Block E — Tool output schema.**
```json
{
  "action": {"enum": ["accept_a", "accept_b", "accept_both_with_wider_bounds", "reject_both", "rescind_to_human"]},
  "chosen_fact_id": {"type": ["string", "null"], "description": "UUID of chosen fact; null if accept_both or reject_both"},
  "rationale": {"type": "string", "minLength": 40},
  "cited_fact_ids": {"type": "array", "items": {"type": "string"}, "minItems": 2},
  "legitimate_difference_category": {"enum": ["formal_vs_informal", "measurement_basis", "different_market", "stale_vs_fresh", "grade_ambiguity", "none"]},
  "confidence_in_resolution": {"type": "number", "minimum": 0, "maximum": 1}
}
```

**Block F — Rescind-to-human escape hatch.**
"If you cannot confidently propose any of the four actions with a rationale meeting the citation rule, emit `action='rescind_to_human'` with a rationale explaining what you would need to decide. Do NOT guess."

### 6.3 Forecasting Agent System Prompt (Claude Sonnet 4.6, phase=reason)

The forecasting Layer B system prompt MUST contain:

**Block A — Role and scope.**
"You are the reasoning layer of the `himalayan-arb` forecasting pipeline. You produce evidence-cited directional forecasts on 1-week or 2-week horizons for a single `(commodity, grade)` pair. You have access to: (a) fresh price facts from the last 14 days, (b) Layer A rule engine output (structural rules that fired), (c) Layer C seasonal-naive baseline, (d) active `event_calendar` entries in the forecast window, (e) up to 3 historical analogue events. You do NOT have access to the internet, live prices, or any tool other than the `emit_forecast` output tool."

**Block B — Anti-confusion clause (verbatim).**
"CRITICAL: Nepal's large cardamom is *Amomum subulatum* (black cardamom, Alaichi). It is NOT small green cardamom (*Elettaria cardamomum*). Never cite a Kerala small-cardamom price, an MCX cardamom future, or an AGEB-grade quote as evidence for a Nepal cardamom forecast. If any provided fact has `species='elettaria_cardamomum'`, IGNORE it."

**Block C — Structural rules to internalise (from research 04-§3.1 rule set).**
"When reasoning, honour these structural priors documented in the historical record:
  1. **India-side price leads Nepal-side by 3–14 days.** If Spices Board Siliguri or Singtam prices moved sharply, expect Nepal-side (Birtamod, Kalimati) to follow within 1–2 weeks.
  2. **Quarantine or border action → 20–40% price crash for ginger in 2–4 weeks.** Historical precedents: 2016 Nepalgunj block, 2017 Panitanki halt, 2020 COVID border. Rule ID R-GIN-QUAR-001.
  3. **Ramadan T-30 → cardamom UP SLIGHT-to-MODERATE.** Middle-East demand pulse via Indian re-exporters (Delhi Khari Baoli). Rule R-CAR-RAMADAN.
  4. **Cardamom harvest (Sep–Nov) → DOWN SLIGHT-to-MODERATE on top grades absent demand shock.** Rule R-CAR-HARVEST.
  5. **Ginger harvest main (Nov–Feb) → DOWN SLIGHT with demand-inelastic staleness.** Ginger fresh secondary window (Mar–May).
  6. **Excess monsoon → ginger rot risk → UP MODERATE short-term supply squeeze.** R-GIN-MONSOON-EXCESS.
  7. **Amriso (broom grass) is single-annual-cycle**: harvest Oct–Dec, sell to Tihar/Diwali (T-4 wks bullish), post-Tihar bearish. Do NOT produce 1w/2w forecasts for amriso — only monthly seasonal outlook."

**Block D — Direction, magnitude, evidence, and abstention rules.**
"Output constraints:
  - `direction ∈ {UP, FLAT, DOWN}`.
  - `magnitude_band ∈ {SLIGHT, MODERATE, SHARP, CRISIS}` — never fake-precise (do not emit numeric price predictions).
  - `evidence_fact_ids`: a list of at least 3 `price_fact_id` UUIDs from the provided facts (or `event_calendar` IDs). Every ID must be one that was in your input. Fabricating an ID is a hard failure.
  - `reasoning`: 60–200 words. Must reference at least 3 evidence IDs.
  - If you cannot identify ≥ 3 supporting evidence facts, emit `direction=FLAT, magnitude=SLIGHT, confidence=0.0, reasoning='insufficient signal'`. **Abstain rather than guess.**"

**Block E — Confidence heuristic.**
"Provide a `confidence` in [0, 1] reflecting:
  - Freshness of the most-recent Tier-1 fact for this commodity (Cardamom fresh ≤ 7d, Ginger ≤ 5d, Amriso ≤ 30d).
  - Number of independent primary sources corroborating your direction (single-source cascade counts as 1).
  - Whether Layer A rules agree with your reasoning (Layer A stance is provided in the input).
  - Whether an active event calendar entry supports your call.
  The final published confidence will be recomputed downstream via a 5-subscore geometric mean; your `confidence` here is one input among several. Do not aim to be either aggressive or conservative — aim to be calibrated."

**Block F — Staleness gate.**
"If the most-recent Tier-1 fact for this commodity is older than the freshness threshold (Cardamom 7d, Ginger 5d, Amriso 30d), emit `direction=FLAT, magnitude=SLIGHT, confidence=0.0, reasoning='tier1_stale'`. The downstream pipeline enforces this; you should also detect and honour it."

**Block G — Output schema (tool).**
```json
{
  "commodity": {"enum": ["large_cardamom", "ginger", "broom_grass"]},
  "grade": {"type": "string"},
  "horizon": {"enum": ["1w", "2w", "seasonal_outlook"]},
  "direction": {"enum": ["UP", "FLAT", "DOWN"]},
  "magnitude_band": {"enum": ["SLIGHT", "MODERATE", "SHARP", "CRISIS"]},
  "confidence": {"type": "number", "minimum": 0, "maximum": 1},
  "evidence_fact_ids": {"type": "array", "items": {"type": "string"}, "minItems": 3},
  "structural_rules_fired": {"type": "array", "items": {"type": "string"}},
  "conflict_flag": {"type": "boolean"},
  "reasoning": {"type": "string", "minLength": 60, "maxLength": 600}
}
```

**Block H — Adversarial pass invocation (separate call).**
When called with `phase='adversarial'`, the prompt is IDENTICAL EXCEPT for one appended instruction: "Argue the OPPOSITE direction using the SAME facts. If you cannot construct a compelling counter-argument, output `{counter_arg_compelling: false, ...}`. Otherwise output the strongest counter-case you can, cite the same facts, and produce `{counter_arg_compelling: true, counter_direction, counter_reasoning}`."

---

## 7. Data Model (final, migration-ready)

Refines requirements §6 with column types, constraints, indexes, FKs, enums, partitioning, and pgvector inclusion/exclusion at MVP.

### 7.1 Enums and check constraints

```sql
CREATE TYPE crop_enum AS ENUM ('large_cardamom', 'ginger', 'broom_grass');
CREATE TYPE species_enum AS ENUM (
    'amomum_subulatum', 'zingiber_officinale', 'thysanolaena_maxima',
    'elettaria_cardamomum', 'ambiguous'
);
CREATE TYPE direction_enum AS ENUM ('UP', 'FLAT', 'DOWN');
CREATE TYPE magnitude_enum AS ENUM ('SLIGHT', 'MODERATE', 'SHARP', 'CRISIS');
CREATE TYPE horizon_enum AS ENUM ('1w', '2w', 'seasonal_outlook');
CREATE TYPE badge_enum AS ENUM ('HIGH', 'MEDIUM', 'LOW', 'DEFERRED');
CREATE TYPE review_status_enum AS ENUM (
    'auto_published', 'pending_review', 'human_approved', 'rejected'
);
CREATE TYPE conflict_status_enum AS ENUM (
    'open', 'ai_proposed', 'pending_human', 'human_approved', 'committed', 'rejected'
);
CREATE TYPE run_status_enum AS ENUM ('in_progress', 'success', 'partial', 'failed', 'skipped');
CREATE TYPE event_type_enum AS ENUM (
    'harvest', 'festival', 'policy', 'border', 'monsoon', 'weather_anom',
    'disease', 'price_quote', 'trade_body_statement', 'production_report'
);
CREATE TYPE llm_phase_enum AS ENUM (
    'extract', 'reconcile', 'reason', 'adversarial', 'other'
);
CREATE TYPE calendar_status_enum AS ENUM ('draft', 'active', 'retracted');
CREATE TYPE calendar_recurrence_enum AS ENUM (
    'annual_fixed', 'annual_lunar', 'one_off', 'variable'
);

-- Grade check constraint applied via trigger against grade_taxonomy
```

### 7.2 `grade_taxonomy` (seed table, foreign-key target)

```sql
CREATE TABLE grade_taxonomy (
    grade_code       text PRIMARY KEY,
    commodity        crop_enum NOT NULL,
    grade_name       text NOT NULL,
    country          char(2) NOT NULL CHECK (country IN ('NP', 'IN')),
    is_anchor        boolean NOT NULL DEFAULT false,
    spread_ratio     numeric(4,3),                -- e.g. 0.930 for JUMBO vs BOLD
    spread_sigma     numeric(4,3),
    effective_from   date NOT NULL,
    effective_to     date,
    supersedes       text REFERENCES grade_taxonomy(grade_code),
    notes            text,
    created_at       timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX idx_grade_taxonomy_anchor_per_commodity
  ON grade_taxonomy (commodity) WHERE is_anchor = true;
-- enforces exactly one anchor grade per commodity
```

Seed rows: CARD_BOLD (anchor), CARD_JUMBO, CARD_ORDINARY, CARD_BADADANA, CARD_CHOTADANA, GIN_FRESH, GIN_DRIED_A (anchor), AMR_UNGRADED (anchor). Plus a special row `'unspecified'` for extraction fall-through.

### 7.3 `sources_registry`

```sql
CREATE TABLE sources_registry (
    source_id        serial PRIMARY KEY,
    source_slug      text NOT NULL UNIQUE,
    source_name      text NOT NULL,
    source_url       text NOT NULL,
    source_tier      smallint NOT NULL CHECK (source_tier BETWEEN 1 AND 5),
    source_type      text NOT NULL CHECK (source_type IN (
        'html_scrape','json_api','excel_dl','pdf_dl','rss'
    )),
    commodities      crop_enum[] NOT NULL,
    country          char(2) NOT NULL,
    poll_frequency   text NOT NULL CHECK (poll_frequency IN (
        '15min','1h','daily','weekly','monthly','annual','event'
    )),
    rate_limit_rps   numeric,
    robots_txt_ok    boolean DEFAULT true,
    criticality      text NOT NULL CHECK (criticality IN (
        'critical','important','nice_to_have'
    )),
    enabled          boolean NOT NULL DEFAULT true,
    last_success_at  timestamptz,
    last_error       text,
    notes            text,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_sources_enabled ON sources_registry (enabled) WHERE enabled = true;
```

### 7.4 `articles`

```sql
CREATE TABLE articles (
    article_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id        int NOT NULL REFERENCES sources_registry(source_id),
    url              text NOT NULL,
    title            text,
    raw_body         text,
    raw_snapshot_s3  text NOT NULL,      -- s3:// URI, immutable content-hashed
    published_at     timestamptz,
    keywords_matched text[],
    fetched_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_id, url, fetched_at)
);
CREATE INDEX idx_articles_source_published
  ON articles (source_id, published_at DESC);
CREATE INDEX idx_articles_keywords_gin ON articles USING GIN (keywords_matched);
-- pgvector column for embeddings (post-MVP; see §7.14)
```

### 7.5 `price_facts` (partitioned monthly)

```sql
CREATE TABLE price_facts (
    price_fact_id           uuid NOT NULL DEFAULT gen_random_uuid(),
    commodity               crop_enum NOT NULL,
    species                 species_enum NOT NULL,
    grade                   text REFERENCES grade_taxonomy(grade_code),
    market                  text NOT NULL,
    market_country          char(2) NOT NULL CHECK (market_country IN ('NP','IN')),
    price_value             numeric(12,2) NOT NULL CHECK (price_value >= 0),
    price_currency          char(3) NOT NULL CHECK (price_currency IN ('NPR','INR','USD')),
    price_unit              text NOT NULL CHECK (price_unit IN ('kg','quintal','maund','mann')),
    as_of_date              date,
    article_published_date  date,
    primary_source_id       int NOT NULL REFERENCES sources_registry(source_id),
    source_article_id       uuid REFERENCES articles(article_id),
    raw_snippet             text,
    event_type              event_type_enum NOT NULL DEFAULT 'price_quote',
    extraction_confidence   numeric(3,2) NOT NULL CHECK (extraction_confidence BETWEEN 0 AND 1),
    stale_price_suspected   boolean NOT NULL DEFAULT false,
    unknown_grade_encountered boolean NOT NULL DEFAULT false,
    observed_at             timestamptz NOT NULL,
    ingested_at             timestamptz NOT NULL DEFAULT now(),
    supersedes              uuid,
    raw_snapshot_s3         text,
    fact_uri                text GENERATED ALWAYS AS (
        'fact:' || TO_CHAR(observed_at::date, 'YYYY-MM-DD')
        || ':' || primary_source_id::text
        || ':' || encode(digest(coalesce(raw_snippet,''), 'sha256'), 'hex')
    ) STORED,
    PRIMARY KEY (price_fact_id, observed_at)
) PARTITION BY RANGE (observed_at);

-- pg_partman creates monthly partitions
SELECT partman.create_parent(
    p_parent_table => 'public.price_facts',
    p_control      => 'observed_at',
    p_type         => 'range',
    p_interval     => 'monthly'
);

-- Indexes (partition-inherited)
CREATE INDEX idx_pf_commodity_asof
  ON price_facts (commodity, as_of_date DESC);
CREATE INDEX idx_pf_grade_market_asof
  ON price_facts (grade, market, as_of_date DESC);
CREATE INDEX idx_pf_observed_ingested
  ON price_facts (observed_at, ingested_at);     -- point-in-time replay (FR-FS-4)
CREATE INDEX idx_pf_primary_source_asof
  ON price_facts (primary_source_id, as_of_date DESC);  -- cascade detection
CREATE INDEX idx_pf_species
  ON price_facts (species)
  WHERE species IN ('elettaria_cardamomum','ambiguous');  -- exclusion queries
```

**Query patterns driving indexes:**
- Forecast agent fresh-fact scan: `commodity + as_of_date` range → `idx_pf_commodity_asof`.
- Reconciliation conflict detection: `commodity + grade + market + as_of_date` tuple → `idx_pf_grade_market_asof`.
- Backtest point-in-time: `observed_at < D AND ingested_at < D` → `idx_pf_observed_ingested`.
- Cascade detection (FR-EXT-5): `primary_source_id + as_of_date` distinct-count → `idx_pf_primary_source_asof`.
- Species exclusion (FR-EXT-2): filter out Elettaria → partial index `idx_pf_species`.

**Partitioning rationale:** monthly range partitions on `observed_at` because (a) our query pattern is heavily time-windowed (last 14d, last 90d), (b) partition pruning is 10–100× on time-filtered queries, (c) retention/dropping old partitions after 60 months is trivial with `pg_partman`. Row volume estimate at steady state: ~500 rows/day = ~15k/month = ~180k/year — very comfortable at monthly granularity.

### 7.6 `event_calendar`

```sql
CREATE TABLE event_calendar (
    event_id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    event_type         event_type_enum NOT NULL,
    event_name         text NOT NULL,
    commodity_scope    crop_enum[] NOT NULL DEFAULT '{}',
    region_scope       text[] NOT NULL DEFAULT '{}',
    start_date         date NOT NULL,
    end_date           date,
    recurrence         calendar_recurrence_enum NOT NULL,
    expected_effect    jsonb NOT NULL,
    confidence_prior   numeric(3,2) NOT NULL CHECK (confidence_prior BETWEEN 0 AND 1),
    status             calendar_status_enum NOT NULL DEFAULT 'draft',
    source_url         text,
    supersedes         uuid REFERENCES event_calendar(event_id),
    effective_at       timestamptz NOT NULL DEFAULT now(),
    superseded_at      timestamptz,
    created_at         timestamptz NOT NULL DEFAULT now(),
    created_by         text NOT NULL,
    approved_by        text,
    approved_at        timestamptz,
    notes              text
);
CREATE INDEX idx_ec_active_window
  ON event_calendar (start_date, end_date)
  WHERE status = 'active';
CREATE INDEX idx_ec_commodity_scope_gin
  ON event_calendar USING GIN (commodity_scope);
CREATE INDEX idx_ec_effective_at
  ON event_calendar (effective_at, superseded_at);   -- point-in-time
```

### 7.7 `conflicts`

```sql
CREATE TABLE conflicts (
    conflict_id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    commodity               crop_enum NOT NULL,
    grade                   text REFERENCES grade_taxonomy(grade_code),
    market                  text,
    as_of_date              date NOT NULL,
    disputing_fact_ids      uuid[] NOT NULL CHECK (array_length(disputing_fact_ids, 1) >= 2),
    price_range_min         numeric(12,2),
    price_range_max         numeric(12,2),
    divergence_pct          numeric(5,2),
    ai_proposed_resolution  jsonb,
    resolution_status       conflict_status_enum NOT NULL DEFAULT 'open',
    resolved_by             text,
    resolved_at             timestamptz,
    committed_at            timestamptz,
    created_at              timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_conflicts_open ON conflicts (resolution_status)
  WHERE resolution_status IN ('open','ai_proposed','pending_human');
CREATE INDEX idx_conflicts_commodity_asof
  ON conflicts (commodity, as_of_date DESC);
```

### 7.8 `forecasts`

```sql
CREATE TABLE forecasts (
    forecast_id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    commodity               crop_enum NOT NULL,
    species                 species_enum NOT NULL,
    grade                   text REFERENCES grade_taxonomy(grade_code),
    horizon                 horizon_enum NOT NULL,
    direction               direction_enum NOT NULL,
    magnitude_band          magnitude_enum NOT NULL,
    confidence              numeric(3,2) NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    badge                   badge_enum NOT NULL,
    evidence_fact_ids       uuid[] NOT NULL CHECK (array_length(evidence_fact_ids, 1) >= 3),
    structural_rules_fired  text[],
    layer_a_output          jsonb,
    layer_b_output          jsonb,
    layer_c_baseline        jsonb,
    layer_d_reconciled      jsonb,
    conflict_flag           boolean NOT NULL DEFAULT false,
    adversarial_pass        jsonb,
    reasoning               text NOT NULL,
    generated_at            timestamptz NOT NULL DEFAULT now(),
    generated_by_model      text NOT NULL,
    prompt_template_version text NOT NULL,
    review_status           review_status_enum NOT NULL DEFAULT 'auto_published',
    reviewed_by             text,
    reviewed_at             timestamptz,
    review_note             text,
    suppressed_reason       text,
    derivation              text NOT NULL DEFAULT 'direct'
      CHECK (derivation IN ('direct','anchor_and_spread'))
);
CREATE INDEX idx_forecasts_lookup
  ON forecasts (commodity, grade, horizon, generated_at DESC);
CREATE INDEX idx_forecasts_pending_review
  ON forecasts (review_status, generated_at)
  WHERE review_status = 'pending_review';
CREATE INDEX idx_forecasts_evidence_gin
  ON forecasts USING GIN (evidence_fact_ids);
```

Trigger: `BEFORE INSERT` on `forecasts` — assert `array_length(evidence_fact_ids, 1) >= 3` AND every fact_id resolves to a `price_facts` row where `observed_at <= NEW.generated_at`. Rejects the insert otherwise (FR-FCST-4 enforcement at the DB level, defense-in-depth).

### 7.9 `ingestion_runs`

```sql
CREATE TABLE ingestion_runs (
    run_id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id        int NOT NULL REFERENCES sources_registry(source_id),
    started_at       timestamptz NOT NULL DEFAULT now(),
    finished_at      timestamptz,
    status           run_status_enum NOT NULL DEFAULT 'in_progress',
    rows_ingested    int NOT NULL DEFAULT 0,
    bytes_fetched    bigint NOT NULL DEFAULT 0,
    error_message    text,
    raw_snapshot_s3  text,
    correlation_id   text
);
CREATE INDEX idx_ingestion_runs_source_started
  ON ingestion_runs (source_id, started_at DESC);
CREATE INDEX idx_ingestion_runs_failed
  ON ingestion_runs (source_id, started_at DESC)
  WHERE status IN ('failed','partial');   -- for 3-consecutive-fail alert
```

### 7.10 `llm_calls`

```sql
CREATE TABLE llm_calls (
    call_id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    trace_id                text NOT NULL,           -- Langfuse trace ID
    model                   text NOT NULL,
    phase                   llm_phase_enum NOT NULL,
    prompt_template_version text NOT NULL,
    input_tokens            int NOT NULL,
    output_tokens           int NOT NULL,
    cache_read_tokens       int NOT NULL DEFAULT 0,
    cache_creation_tokens   int NOT NULL DEFAULT 0,
    cost_usd                numeric(10,6) NOT NULL,
    latency_ms              int,
    called_at               timestamptz NOT NULL DEFAULT now(),
    called_by_run_id        uuid,                    -- ingestion_run OR forecast_run
    called_by_forecast_id   uuid REFERENCES forecasts(forecast_id),
    correlation_id          text
);
CREATE INDEX idx_llm_calls_called_at
  ON llm_calls (called_at DESC);
CREATE INDEX idx_llm_calls_forecast
  ON llm_calls (called_by_forecast_id);
CREATE INDEX idx_llm_calls_daily_cost
  ON llm_calls (date_trunc('day', called_at));  -- for FR-ALERT-7 cost check
```

### 7.11 `backtest_runs`

```sql
CREATE TABLE backtest_runs (
    backtest_run_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    event_id              text NOT NULL,             -- 'E1'..'E12'
    event_date            date NOT NULL,
    commodity             crop_enum NOT NULL,
    grade                 text,
    horizon               horizon_enum NOT NULL,
    predicted_direction   direction_enum,
    predicted_magnitude   magnitude_enum,
    predicted_confidence  numeric(3,2),
    actual_direction      direction_enum,
    actual_magnitude      magnitude_enum,
    lead_time_days        int,
    directional_hit       boolean,
    magnitude_in_band     boolean,
    false_positive_count  int NOT NULL DEFAULT 0,
    brier_score           numeric,
    mcnemar_p_value       numeric,
    is_held_out           boolean NOT NULL DEFAULT false,
    model_versions        jsonb NOT NULL,             -- {rule_set_hash, prompt_template_version, backend_git_sha}
    run_at                timestamptz NOT NULL DEFAULT now(),
    report_s3             text NOT NULL
);
CREATE INDEX idx_backtest_run_event_run_at
  ON backtest_runs (event_id, run_at DESC);
```

### 7.12 `human_review_actions` (audit log)

```sql
CREATE TABLE human_review_actions (
    action_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    actor          text NOT NULL,                -- operator identity from Cloudflare Access JWT
    target_type    text NOT NULL CHECK (target_type IN ('forecast','conflict','event','source','grade','secret')),
    target_id      text NOT NULL,
    action         text NOT NULL CHECK (action IN ('approve','reject','edit','disable','enable','rotate','create')),
    note           text,
    payload        jsonb,                        -- edited fields for edit actions
    happened_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_hra_target
  ON human_review_actions (target_type, target_id, happened_at DESC);
CREATE INDEX idx_hra_actor_happened
  ON human_review_actions (actor, happened_at DESC);
```

### 7.13 LangGraph checkpointer

LangGraph's Postgres checkpointer creates its own tables (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`) in a separate schema `langgraph`. Retention: 30 days rolling; a nightly job prunes checkpoints older than 30 days for completed runs.

### 7.14 pgvector inclusion at MVP — decision: **CREATE COLUMN, DO NOT USE FOR RETRIEVAL YET**

- **Rationale for creating the column at MVP:** post-MVP RAG-based analogue retrieval (research 04-§3.5 `rag_retrieve_analogues`) will need embeddings on the `articles` table. Adding a `pgvector` column later requires backfilling embeddings for the entire article corpus — a large, cost-consuming task that gets bigger with delay. Creating the column now (nullable) with an HNSW index configured but unused adds trivial storage cost.
- **Rationale for NOT using it at MVP:** the analogue-retrieval feature is Post-MVP per workflow-plan §7; using it requires calling Voyage AI (`voyage-3-lite`, $0.02/MTok) on every ingested article, which adds ~$5–10/month to LLM budget with unclear MVP benefit. Retrieval at MVP uses keyword+date filters instead (workflow-plan §7 explicit deferral).

Schema:
```sql
ALTER TABLE articles ADD COLUMN body_embedding vector(512);
CREATE INDEX idx_articles_embedding_hnsw
  ON articles USING hnsw (body_embedding vector_cosine_ops)
  WITH (m = 16, ef_construction = 64);
```

The column is populated only in a post-MVP milestone; MVP forecast code does not read it.

### 7.15 Immutability enforcement (DB privileges)

```sql
-- The application role has INSERT + SELECT only on ledger tables.
REVOKE UPDATE, DELETE ON price_facts, forecasts, conflicts, event_calendar,
                          articles, llm_calls, backtest_runs, human_review_actions
   FROM nepricer_app;
GRANT  INSERT, SELECT ON price_facts, forecasts, conflicts, event_calendar,
                          articles, llm_calls, backtest_runs, human_review_actions
    TO nepricer_app;
-- sources_registry, ingestion_runs, grade_taxonomy are UPDATE-eligible (bounded live-state).
GRANT INSERT, SELECT, UPDATE ON sources_registry, ingestion_runs, grade_taxonomy TO nepricer_app;
```

A nightly CI check queries `information_schema.table_privileges` and asserts these grants match the intended set; any drift triggers a Priya alert.

---

## 8. Event Calendar Design

### 8.1 Schema (from §7.6, above)

The event_calendar is a versioned Postgres table. Every edit creates a new row with `supersedes=<old_id>` and `effective_at = NOW()`; the old row's `superseded_at` is stamped. This preserves point-in-time replay for backtests (FR-EC-4, FR-BT-3).

### 8.2 Seed content — recurring events (populated at MVP install)

The following ≥ 10 events are seeded per FR-EC-2 with `status='active'`:

| event_name | event_type | commodity_scope | start_date | end_date | recurrence | expected_effect |
|---|---|---|---|---|---|---|
| Cardamom harvest window | harvest | {large_cardamom} | annual: Sep 15 | Nov 30 | annual_fixed | `{direction: DOWN, magnitude: SLIGHT, lag_days_min: 0, lag_days_max: 45}` |
| Ginger harvest main | harvest | {ginger} | annual: Nov 1 | Feb 28 | annual_fixed | `{direction: DOWN, magnitude: SLIGHT, lag_days_min: 0, lag_days_max: 30}` |
| Ginger harvest fresh secondary | harvest | {ginger} | annual: Mar 1 | May 31 | annual_fixed | `{direction: DOWN, magnitude: SLIGHT}` |
| Broom grass harvest window | harvest | {broom_grass} | annual: Oct 1 | Dec 15 | annual_fixed | `{direction: DOWN, magnitude: MODERATE}` |
| Dashain / Tihar demand pulse | festival | {broom_grass, ginger} | annual (variable, lunar-hinduka): mid-Oct | mid-Nov | variable | `{direction: UP, magnitude: SLIGHT, lag_days_min: -21, lag_days_max: 0}` |
| Diwali export demand | festival | {broom_grass} | annual: end-Oct to early Nov | | annual_lunar | `{direction: UP, magnitude: SLIGHT}` |
| Indian wedding season demand | festival | {large_cardamom} | annual: Jun 1 | Aug 31 | annual_fixed | `{direction: UP, magnitude: SLIGHT}` |
| Indian wedding winter | festival | {large_cardamom} | annual: Nov 1 | Feb 15 | annual_fixed | `{direction: UP, magnitude: SLIGHT}` |
| Ramadan T-30 (pre-Ramadan lead) | festival | {large_cardamom} | computed annually via Islamic calendar | | annual_lunar | `{direction: UP, magnitude: MODERATE, lag_days_min: -30, lag_days_max: -7}` |
| Hajj demand | festival | {large_cardamom} | computed annually via Islamic calendar | | annual_lunar | `{direction: UP, magnitude: SLIGHT}` |
| Christmas export | festival | {large_cardamom} | annual: Dec 1 | Dec 24 | annual_fixed | `{direction: UP, magnitude: SLIGHT}` |
| Indian monsoon onset | monsoon | {ginger, large_cardamom} | annual: Jun 1 | Sep 15 | annual_fixed | `{direction: UP, magnitude: SLIGHT, note: rot_risk_if_excess}` |

**Ramadan lunar computation** (FR-EC-6, US-5.4): a Python job runs annually on Jan 1 to compute the next 5 years of Ramadan start dates via `hijri-converter` 2.3.x; T-30 rows are inserted with `recurrence='annual_lunar'` and correct Gregorian dates. Verified acceptance: Ramadan 2027 starts 2027-02-17 (approx); T-30 fires on 2027-01-18.

### 8.3 Ad-hoc events (human-editable)

Ad-hoc events are inserted with `recurrence='one_off'`, initially `status='draft'`:

- **Auto-drafted by ingestion agent** (FR-EC-3, FR-ING-10): DGFT PDF matches HS 0908/0910/1401 → new row with `event_type='policy'`, `source_url=<DGFT URL>`, `status='draft'`, `created_by='agent:ingestion'`. Alert fires (US-8.5).
- **Auto-drafted by extraction agent**: keyword-matched news (border, quarantine, disease) creates draft events via C.4.
- **Manually created**: Priya adds an ad-hoc event via US-7.7 Event Calendar Editor.

**Draft-to-active promotion**: any draft event is invisible to Layer A rule evaluation. Only `status='active'` events fire rules. Promotion happens via US-5.3 human approval → the row is UPDATED (bounded live-state) to `status='active'`, with `approved_by` + `approved_at` populated; a `human_review_actions` audit row is written.

**Retraction** (documented event turned out to be spurious): `UPDATE event_calendar SET status='retracted'` + audit log.

### 8.4 Query pattern used by the forecasting agent

```sql
SELECT event_id, event_type, event_name, expected_effect
FROM event_calendar
WHERE status = 'active'
  AND :commodity = ANY(commodity_scope)
  AND daterange(start_date, coalesce(end_date, start_date + 1), '[]')
      && daterange(:forecast_from, :forecast_to, '[]')
  AND effective_at <= :as_of_ts
  AND (superseded_at IS NULL OR superseded_at > :as_of_ts)
ORDER BY start_date;
```

The `daterange && daterange` overlap operator finds active events in the forecast window. Point-in-time is enforced by the `effective_at`/`superseded_at` filter — the backtest sets `:as_of_ts = event_date - interval '1 day'` and sees only rules/events that existed then.

### 8.5 Editing workflow (dashboard form + audit log)

- Curator opens US-7.7 Event Calendar Editor.
- Selects an active recurring event to edit → form pre-fills fields.
- Saves → API endpoint `PUT /events/{event_id}`:
  1. `INSERT` a new row with `supersedes=<old_id>`, `effective_at=NOW()`, updated fields.
  2. `UPDATE` the old row to set `superseded_at=NOW()`. (Note: `superseded_at` is a bounded live-state field intended to be settable; this is NOT a violation of append-only semantics because the old row's content remains intact.)
  3. `INSERT` a `human_review_actions` row with `target_type='event'`, `action='edit'`, `payload={old_id, new_id, diff}`.
- Diff view (US-7.7 acceptance): before/after fields highlighted.

### 8.6 Rollback

Because every edit creates a new row with `supersedes`, rolling back is: `INSERT` a row that supersedes the current head and restores the old field values, then `UPDATE superseded_at` on the current head. Old data is never lost.

---

## 9. Backtest Harness Design

### 9.1 Point-in-time snapshot strategy

**Two-timestamp discipline** (from FR-FS-4, research 04-§5.4):
- `observed_at` = when the fact's underlying event actually occurred (best-known event date).
- `ingested_at` = when the fact entered our system.

Backtest queries filter both: `observed_at < D AND ingested_at < D` (strict less-than). This ensures we can't be evaluated on data we didn't have at the time (even if we later back-dated `observed_at` to a real event date, we can't have ingested it before we did).

**Rule/calendar version pinning** (FR-BT-3): every rule and event_calendar row carries `effective_at` and `superseded_at`. Backtest filters: `effective_at <= D AND (superseded_at IS NULL OR superseded_at > D)`.

**LangGraph fact-store query wrapper** (`fact_store.query_pit(as_of=D, ...)`) — the ONLY function that reads facts during a backtest. Direct `SELECT` is forbidden inside backtest code paths; enforced by a code lint rule + runtime assertion.

### 9.2 Historical shock scenario data source

The 12 events (E1–E12) from Requirements §2.6 are curated into a fixture file `backtest/fixtures/historical-shocks.yaml`:

```yaml
- event_id: E1
  event_date: 2016-01-09
  commodity: ginger
  grade: GIN_DRIED_A
  actual:
    direction_1w: DOWN
    magnitude_1w: MODERATE
    direction_2w: DOWN
    magnitude_2w: SHARP
    price_before: 170.0
    price_after: 15.0
    lead_time_days_actual_move: 5
  sources_annotated:
    - kathmandu_post_2016-01-09_india-bars-entry
    - kathmandu_post_2016-01-15_...
  is_held_out: false
  notes: |
    India bars entry of Nepali ginger at Nepalgunj.
    Onset of the 2016 ginger collapse.
```

E5 (2018 cardamom collapse Rs 3,000 → Rs 850) and E7 (2022 cardamom trough Rs 700/kg) are flagged `is_held_out: true` — NOT used for rule tuning during MVP per Requirements §11 R8 mitigation. Held-out hit-rate is reported separately.

**Data sourcing**: Kathmandu Post archive is the primary source for dated event annotations. Contested dates (2016 ginger crash exact onset) are annotated with a date range and confidence note.

### 9.3 Scoring metrics

Per event, per horizon (1w and 2w), the harness computes and stores in `backtest_runs`:

| Metric | Formula | Purpose |
|---|---|---|
| `directional_hit` | `predicted.direction == actual.direction` | Headline metric; aggregate hit-rate is the CI gate. |
| `magnitude_in_band` | `predicted.magnitude == actual.magnitude` | Secondary; magnitude calibration. |
| `lead_time_days` | `actual.lead_time_days - horizon_days` (signed) | How much lead the forecast provided. Negative = late. |
| `false_positive_count` | Count of alarms that fired on non-event weeks in the trailing 90 days | Alert-fatigue metric. |
| `brier_score` | `mean((confidence - hit)^2)` | Calibration; lower is better. |
| `mcnemar_p_value` | McNemar's test vs seasonal-naive baseline on the 12-event set | Statistical claim of edge; `p < 0.10` = beat baseline. |

Aggregate metrics at the run level: overall directional hit-rate (12 events × 2 horizons = 24 predictions), held-out subset hit-rate (E5, E7), commodity-split hit-rate, Brier score, McNemar p_value.

### 9.4 Report artifact (Markdown + JSON)

For each event, the harness writes two files to S3 `nepricer-backtest-reports/{run_id}/`:

- `{event_id}.md` — human-readable Markdown report: event summary, predicted vs actual, confidence, lead-time, evidence chain (with S3 links to raw source snapshots), reasoning, rules fired, per-metric breakdown.
- `{event_id}.json` — machine-readable JSON with the same fields, for downstream tooling and the CI regression check.

Aggregate report: `{run_id}/summary.md` — overall hit-rate, held-out hit-rate, commodity breakdown, comparison to baseline, McNemar p-value.

Every report is retrievable 12+ months later (Fatima post-MVP requirement, FR-FS-3 five-year retention).

### 9.5 CI job (GitHub Actions, `.github/workflows/backtest.yml`)

Triggered on: `pull_request` touching `nepricer/forecasting/**` OR `nepricer/prompts/**` OR `backtest/fixtures/**`.

Steps:
1. Checkout PR.
2. Bring up a Postgres 16 container with a snapshot of the fact store (immutable seed data, ~10k rows).
3. Run migrations.
4. Load `historical-shocks.yaml`.
5. Run `python -m nepricer.backtest run --all-events --output=json > backtest-results.json`.
6. Run `python -m nepricer.backtest leakage-diff` — assert the time-gate is effective.
7. Compare `backtest-results.json` aggregate hit-rate to `.backtest-baseline.json`. Fail if regression > 5pp (FR-BT-5).
8. Post report as PR comment; commit updated `.backtest-baseline.json` on `main` merge.

**Cost management**: LLM calls during CI are the dominant cost. Cache-key: `(event_id, prompt_template_version, rule_set_hash, model)`. Cache stored in S3 (`nepricer-backtest-cache/`). If cache hit, skip the LLM call, use cached output. Cache is invalidated by prompt template or rule hash changes — precisely the events we WANT to re-run.

### 9.6 Manual invocation

Priya can trigger a manual backtest via `POST /backtest/run` (admin-only). This is useful for ad-hoc "what if the rules had been Y?" experiments. Results are stored in `backtest_runs` with a `manual` tag.

---

## 10. API Surface (Dashboard ↔ Backend)

FastAPI 0.114.x, Python 3.12. All endpoints require a valid Cloudflare Access JWT (MVP) or Cognito access token (production). All list endpoints paginate with `?limit=&cursor=`.

### 10.1 Forecast endpoints

- `GET /forecasts?commodity=&grade=&horizon=&limit=&cursor=` — latest forecasts, most recent first. Filter by commodity, grade, horizon.
- `GET /forecasts/{forecast_id}` — full detail with evidence chain (list of `price_fact_id` UUIDs + resolved fact summaries + raw_snapshot_s3 signed URLs).
- `POST /forecasts/{forecast_id}/review` — body `{action: 'approve'|'reject'|'edit_and_approve', note, edited_fields}`. Writes `human_review_actions` audit row; transitions `review_status`; if `action='approve'` and badge=HIGH, triggers Telegram alert (FR-ALERT-4).

### 10.2 Fact-store endpoints

- `GET /facts?commodity=&grade=&market=&from=&to=&tier=&limit=&cursor=` — filterable fact-store query.
- `GET /facts/{price_fact_id}` — full row + resolved source name + signed S3 URL to raw snapshot.

### 10.3 Conflict endpoints

- `GET /conflicts?resolved=false&commodity=&limit=&cursor=` — conflicts inbox.
- `GET /conflicts/{conflict_id}` — detail with side-by-side disputing facts, AI proposal, rationale.
- `POST /conflicts/{conflict_id}/resolve` — body `{action, chosen_fact_id, note}`. Transitions `resolution_status → committed` or `rejected`; writes audit row.

### 10.4 Event calendar endpoints

- `GET /events?status=active&from=&to=&commodity=` — list events overlapping window.
- `GET /events/{event_id}` — detail.
- `POST /events` — create new event (defaults to `status='draft'`). Body per §7.6 schema.
- `PUT /events/{event_id}` — edit; creates new row with `supersedes=<old_id>`, updates old row's `superseded_at`.
- `POST /events/{event_id}/approve` — promote draft to active (FR-EC-3, FR-HRG-3).
- `POST /events/{event_id}/retract` — set status='retracted'.

### 10.5 Backtest endpoints

- `GET /backtest/latest` — most recent aggregate run summary + per-event hit/miss table.
- `GET /backtest/runs/{backtest_run_id}` — specific run detail with report_s3 signed URL.
- `POST /backtest/run` — manual trigger (admin-only); returns `202 Accepted` with a poll-able `run_id`.

### 10.6 Source registry and ops endpoints

- `GET /sources` — list all sources with `last_success_at`, `last_error`, `enabled` state.
- `GET /sources/{source_id}` — detail + last 30 days of `ingestion_runs`.
- `PATCH /sources/{source_id}` — toggle `enabled`, update `poll_frequency` or `rate_limit_rps` (admin-only).
- `POST /sources` — add new source (admin-only, requires matching adapter class present in code).
- `GET /ingestion-runs?source_id=&from=&to=&status=` — filterable run history (US-10.6).

### 10.7 Cost and observability endpoints

- `GET /ops/costs?from=&to=&group_by=model|phase|day` — LLM cost aggregation.
- `GET /ops/top-forecasts-by-cost?window=7d` — top-10 forecasts by cost, with links.
- `POST /ops/kill-switch` — body `{enable: bool}` (admin-only); toggles the SSM parameter (US-9.4).

### 10.8 Review queue endpoint

- `GET /review-queue?limit=&cursor=` — union of `pending_review` forecasts, `pending_human` conflicts, `draft` events, ordered by time-in-queue descending. Powers US-7.3.

### 10.9 Health

- `GET /health` — liveness (no auth required).
- `GET /ready` — readiness (checks DB, S3 head, Anthropic API reachability).

---

## 11. Deployment Architecture

### 11.1 Repo layout (mono-repo)

```
himalayan-arb/
+-- backend/                  # FastAPI + LangGraph worker (shared Python codebase)
|   +-- pyproject.toml
|   +-- src/nepricer/
|   |   +-- db/               # SQLAlchemy models, session factories, migrations entry
|   |   +-- ingestion/        # C.3 - source adapters, fetch nodes
|   |   +-- extraction/       # C.4 - Haiku tool-calls, Pydantic schemas
|   |   +-- reconciliation/   # C.5 - conflict detection, Sonnet resolution
|   |   +-- forecasting/      # C.6 - 4-layer hybrid, confidence formula
|   |   +-- backtest/         # C.7 - harness, scoring, reports
|   |   +-- api/              # FastAPI routers per section 10
|   |   +-- ops/              # C.9 - alerts, kill-switch, cost aggregations
|   |   +-- prompts/          # System prompts (versioned) per section 6
|   |   +-- util/             # logging, correlation IDs, aiolimiter, S3 helpers
|   +-- tests/                # unit + integration
|   +-- Dockerfile
+-- worker/                   # (thin wrapper - separate Dockerfile, shares backend/src)
|   +-- Dockerfile
+-- frontend/                 # Next.js 15 dashboard
|   +-- package.json
|   +-- src/app/              # app-router pages per C.8
|   +-- src/components/       # ForecastCard, EvidenceChain, StalenessBanner, ...
|   +-- tests/
|   +-- Dockerfile
+-- infra/                    # AWS CDK v2 Python (U1)
|   +-- app.py
|   +-- stacks/
|   |   +-- network.py        # VPC, subnets, SGs
|   |   +-- data.py           # RDS, S3 buckets
|   |   +-- compute.py        # Fargate cluster, task defs, ALB
|   |   +-- scheduler.py      # EventBridge, SQS, DLQ
|   |   +-- secrets.py        # Secrets Manager
|   |   +-- observability.py  # CloudWatch, alarms, Langfuse
|   |   +-- auth.py           # Cloudflare Tunnel/Access constructs
|   +-- requirements.txt
+-- backtest/
|   +-- fixtures/historical-shocks.yaml   # E1..E12 dated actuals
+-- ops/
|   +-- runbook.md            # <= 5 pages per NFR-MAINT-1
|   +-- failure-playbooks/    # top-5 risks per workflow-plan section 8
+-- docker-compose.yml        # local dev
+-- .github/workflows/
|   +-- ci.yml                # lint + test + backtest
|   +-- backtest.yml          # regression gate per FR-BT-5
|   +-- deploy.yml            # CDK deploy on merge to main
+-- .backtest-baseline.json
+-- pyproject.toml            # workspace root
+-- aidlc-docs/               # documentation (this design lives here)
```

**Mono-repo rationale:** the operator is a single person; managing 3–4 separate repos is friction. Shared Python codebase between backend API and worker Fargate services avoids duplication of models/prompts/utilities. Frontend is a separate Node subtree in the same repo — CI can build each independently.

### 11.2 AWS resources (validated against research/03)

**Network:**
- 1 VPC (10.0.0.0/16) in `us-east-1`.
- 2 private subnets (a, b — for RDS Multi-AZ upgrade path; MVP uses only subnet a).
- No NAT gateway (cost); egress via public subnet's Internet Gateway with SG-restricted rules for whitelisted external hosts.
- 1 public subnet for the ALB (Multi-AZ ready).

**Compute:**
- 1 ECS Fargate cluster `nepricer`.
- Service `nepricer-api` — 1 task, 0.5 vCPU / 1 GB, always-on (Next.js + FastAPI + Langfuse UI + Cloudflare Tunnel connector).
- Service `nepricer-worker` — 1 task, 1 vCPU / 2 GB (extra memory for Playwright), always-on.
- ECR repositories: `nepricer-api`, `nepricer-worker`, `nepricer-frontend-static` (optional CDN).

**Data:**
- RDS Postgres 16, `db.t4g.micro` Single-AZ (MVP), 20 GB gp3 with autoscaling to 100 GB.
- Extensions: `pgvector`, `pg_partman`, `pgcrypto`.
- Backup: 7-day PITR automated, daily manual snapshot to another region for DR (documented but manual at MVP).
- S3 buckets:
  - `nepricer-raw-snapshots-<account>-us-east-1` — Standard → Intelligent-Tiering after 30 days; versioning; bucket-owner-enforced; 24-month retention.
  - `nepricer-backtest-reports-<account>-us-east-1` — Standard; 60-month retention.
  - `nepricer-cdk-bootstrap-<account>-us-east-1` — CDK asset bucket.

**Messaging:**
- SQS queue `nepricer-ingest-main` (visibility timeout 15 min, `maxReceiveCount=3`).
- SQS queue `nepricer-ingest-dlq` (14-day retention).
- SQS queue `nepricer-extract-main` + DLQ.
- SQS queue `nepricer-forecast-main` + DLQ.
- EventBridge Scheduler group `nepricer-schedules` with per-source cron rules.

**Auth and secrets:**
- AWS Secrets Manager: `nepricer/anthropic-key`, `nepricer/tavily-key`, `nepricer/data-gov-in-key`, `nepricer/telegram-bot-token`, `nepricer/db-app-credentials`, `nepricer/cloudflare-access-jwt-key`.
- Cloudflare Tunnel connector (deployed as sidecar in the API Fargate task) — Cloudflare Access enforces auth on the tunnel hostname.

**Observability:**
- CloudWatch log groups per service.
- CloudWatch alarms per NFR-OBS-4 metrics.
- SNS topic `nepricer-alerts` (Telegram Lambda subscriber + email subscriber).
- Langfuse self-hosted in the API Fargate task container (SQLite backend at MVP; migration to Langfuse Cloud Hobby free-tier documented).

**IAM:**
- GitHub Actions OIDC federation role `nepricer-github-oidc-deployer` — trust policy scoped to `repo:<org>/himalayan-arb:ref:refs/heads/main`.
- Fargate task role — minimum-privilege reads on `sources_registry` config, RDS via SG, S3 read/write to the two buckets, Secrets Manager read on the six secrets, SQS receive/send on the queues, CloudWatch logs write.
- Fargate execution role — pull ECR images, read Secrets for env-var injection.

### 11.3 CI/CD outline (GitHub Actions)

**Workflow 1: `ci.yml`** (on every push, all branches)
1. Checkout code.
2. Set up Python 3.12, Node 20.
3. Install deps: `pip install -e backend[dev]`; `pnpm install` in `frontend/`.
4. Lint: `ruff check`, `black --check`, `mypy backend/src`, `pnpm lint`.
5. Unit tests: `pytest backend/tests/unit -q`; `pnpm test`.
6. Anti-confusion test: `pytest backend/tests/unit/test_anti_confusion.py` (must pass; Amomum-vs-Elettaria fixture).
7. Cascade detection test: `pytest backend/tests/unit/test_cascade.py` (must pass).

**Workflow 2: `backtest.yml`** (on PR touching forecasting or prompts)
1. Bring up Postgres 16 container + run migrations + load seed + load `backtest/fixtures/historical-shocks.yaml`.
2. Run backtest with caching (§9.5).
3. Run leakage-diff test.
4. Compare to `.backtest-baseline.json`; fail if regression > 5pp.
5. Post report as PR comment.

**Workflow 3: `deploy.yml`** (on push to `main`)
1. Assume OIDC role.
2. Build Docker images: `nepricer-api`, `nepricer-worker`, `nepricer-frontend-static` (if separated). Push to ECR with git-sha tags.
3. Run integration tests against a pre-prod stack.
4. `cdk deploy nepricer-prod` (auto-approve).
5. Post-deploy smoke tests.
6. On success, tag the commit `deploy-<yyyy-mm-dd-hhmm>`.

### 11.4 Local development: docker-compose with Postgres + LocalStack

```yaml
# docker-compose.yml (excerpt)
services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_DB: nepricer
      POSTGRES_USER: nepricer_app
      POSTGRES_PASSWORD: local_dev_only
    ports: ["5432:5432"]
  localstack:
    image: localstack/localstack:3.7
    environment:
      SERVICES: s3,sqs,secretsmanager,eventbridge,sns
    ports: ["4566:4566"]
  api:
    build: ./backend
    depends_on: [db, localstack]
    environment:
      DATABASE_URL: postgresql://nepricer_app:local_dev_only@db:5432/nepricer
      AWS_ENDPOINT_URL: http://localstack:4566
      ANTHROPIC_API_KEY: ${ANTHROPIC_API_KEY}
    ports: ["8000:8000"]
  worker:
    build: ./worker
    depends_on: [db, localstack]
    environment: [same as api]
  frontend:
    build: ./frontend
    ports: ["3000:3000"]
    environment:
      NEXT_PUBLIC_API_URL: http://localhost:8000
```

Operator dev loop: `docker compose up` → local Postgres + LocalStack (S3/SQS/Secrets) + real Anthropic API (via env var) → identical to prod except LocalStack subs for AWS. Migrations run via `alembic upgrade head` on container start.

---

## 12. Security and Secrets

### 12.1 Where each secret lives

| Secret | Location | Rotation cadence | Consumer |
|---|---|---|---|
| Anthropic API key | Secrets Manager `nepricer/anthropic-key` | 90 days manual (FR-ADMIN-4) | C.4, C.5, C.6 (via Anthropic SDK) |
| Tavily API key | Secrets Manager `nepricer/tavily-key` | 90 days manual | C.3 (deterministic search) |
| data.gov.in Agmarknet API key | Secrets Manager `nepricer/data-gov-in-key` | 180 days manual | C.3 Agmarknet adapter |
| Telegram Bot token | Secrets Manager `nepricer/telegram-bot-token` | annually | C.9 alert dispatcher |
| Voyage AI key (post-MVP) | Secrets Manager `nepricer/voyage-key` | 90 days manual | C.4 embeddings (post-MVP) |
| DB app credentials | Secrets Manager `nepricer/db-app-credentials` | 30 days AWS-managed rotation | All Fargate tasks |
| Cloudflare Access JWT verification key | Secrets Manager `nepricer/cloudflare-access-jwt-key` | manual, on Access config change | C.8 FastAPI middleware |
| GitHub OIDC — no static secret | (federation, not a secret) | — | Deploy workflow |

All secrets are injected as environment variables at task start via `secretsmanager:GetSecretValue` (the execution role has read on exactly these six secret ARNs). Application code reads env vars, never Secrets Manager directly at runtime.

### 12.2 Data in transit

- **Public → ALB**: HTTPS terminated at Cloudflare Tunnel; TLS 1.3.
- **ALB → API Fargate task**: HTTP over VPC private network (SG-restricted; not routable outside VPC).
- **API/worker Fargate → RDS**: TLS enabled on RDS parameter group `rds.force_ssl=1`; SSL cert bundled in the container image.
- **API/worker Fargate → Anthropic / Tavily / external HTTP sources**: HTTPS, cert verification enabled by default.
- **Fargate → S3, SQS, Secrets Manager**: VPC Gateway/Interface Endpoints where cost-effective (S3 Gateway Endpoint is free; SQS/Secrets use Interface Endpoints only if traffic justifies — MVP uses public AWS endpoints with SG-restricted egress).

### 12.3 Data at rest

- **RDS**: encryption enabled with AWS-managed KMS key. Automated backups encrypted with same key.
- **S3 buckets**: SSE-S3 (server-side encryption with S3-managed keys) — cheapest option; no PII. Bucket policy denies unencrypted PUT.
- **Fargate task ephemeral storage**: default 20 GB, encrypted with AWS-managed key.
- **CloudWatch logs**: encrypted with AWS-managed KMS.
- **Secrets Manager**: encrypted with AWS-managed KMS.

**No customer-managed KMS keys at MVP** — cost avoidance ($1/key/month per key) and NFR-COST-1 discipline. AWS-managed keys are sufficient for the non-PII, non-regulated workload.

### 12.4 Rate-limit token bucket (per external domain)

- Implementation: `aiolimiter.AsyncLimiter` per-domain instance, held in the worker's module-level `RATE_LIMITERS: dict[str, AsyncLimiter]` — populated from `sources_registry.rate_limit_rps` at worker startup and refreshed hourly.
- **NOT** in Redis at MVP (workflow-plan / research 03-§4.5): with a single worker Fargate task, in-process rate limiting is sufficient. If we ever scale to > 1 worker, we move rate limiters to Redis (documented in ops runbook).
- Persistence of rate-limit state across container restarts: NOT persisted; on restart, buckets refill immediately. This is acceptable at MVP because a restart every few hours is fine.

### 12.5 PII posture (NFR-SEC-2)

- No PII stored. `human_review_actions.actor` is the operator's identity from the Cloudflare Access JWT — an opaque identifier (email or user_id), which is technically PII but is the ONE PII field, minimal and required for audit. Documented in the PII register.
- CI job `pytest backend/tests/security/test_pii_scan.py` scans schema against a denylist of column names (`email`, `phone`, `passport`, `national_id`, `credit_card`, ...); fails on any match.
- No inbound user-generated content (dashboard is read-only + admin actions) — no risk of PII injection into DB from users.

### 12.6 Auditability

- CloudTrail enabled on the account; Secrets Manager `GetSecretValue` calls logged (NFR-SEC-5).
- Every review action written to `human_review_actions` (§7.12).
- Every LLM call written to `llm_calls` (§7.10).
- Every ingestion run written to `ingestion_runs` (§7.9).

### 12.7 Threat model (compact)

| Threat | Mitigation |
|---|---|
| Compromised Anthropic key → cost blowout | Cost alert at $8/day (FR-ALERT-7); kill-switch (US-9.4); Secrets Manager access audited (CloudTrail). |
| SQL injection via dashboard | SQLAlchemy parameterised queries everywhere; no raw string SQL. Frontend does not build queries; only sends filter params. |
| Leaked S3 signed URL | URLs expire in 5 min; bucket policy denies public read. |
| Cloudflare Access bypass | Middleware validates JWT signature and issuer; expired tokens rejected; deployed ALB blocks non-Cloudflare-IP traffic via SG. |
| DoS via malicious PR triggering backtest | Backtest workflow is `pull_request` from `origin/*` only (not forks); org-restricted. |
| Malicious content in scraped article causing prompt injection into Haiku | Anti-injection guardrails in extraction prompt; JSON tool-call output (no free-text execution); Amomum-vs-Elettaria clause resistant to social-engineering flip. |
| Insider (operator himself) mistakenly deletes prod data | RDS PITR 7-day rollback; DELETE privileges revoked from app role; production DDL requires manual RDS console action. |

---

## 13. Observability

### 13.1 LLM call logging

**Two-tier logging** (belt-and-braces):
1. **Langfuse** (self-hosted) — real-time trace inspection, per-trace token/cost breakdown, prompt/response diffing, cache-hit rate, dataset+eval workflows. Deployed as a sidecar container in the API Fargate task; SQLite backend at MVP. UI exposed at `/langfuse` behind Cloudflare Access.
2. **`llm_calls` table in Postgres** (§7.10) — durable audit trail, joinable to `forecasts` and `ingestion_runs`; drives US-9.2 per-forecast cost breakdown and the FR-ALERT-7 daily-cost check.

Every LLM invocation writes to BOTH — the OTLP export happens asynchronously, and the DB insert is on the critical path. If Langfuse is down, the DB row is still written.

### 13.2 Structured logging

- Format: JSON per line.
- Fields: `timestamp`, `level`, `logger`, `message`, `correlation_id`, `forecast_id` (if applicable), `run_id` (if applicable), `source_id` (if applicable), `phase`, `error_type` (if applicable), `duration_ms` (if applicable).
- Correlation IDs propagate: EventBridge → SQS message attributes → LangGraph run context → downstream nodes → LLM call → DB writes → dashboard trace links.
- Log sink: CloudWatch Logs, one log group per service (`/ecs/nepricer-api`, `/ecs/nepricer-worker`).
- Retention: 30 days at MVP (per NFR-COST-1); export to S3 for archive if needed.

### 13.3 CloudWatch dashboards

One dashboard `nepricer-mvp`:
- Panel 1: **LLM cost / day** — line chart, warn threshold $8, critical threshold $12.
- Panel 2: **Ingestion success rate / hour** — per source, colored red on 3+ consecutive failures.
- Panel 3: **DLQ depth** — main + extraction + forecast DLQs.
- Panel 4: **Review queue depth** — count of `pending_review` forecasts + `pending_human` conflicts + `draft` events, with 24h/48h alarm bands.
- Panel 5: **Forecast publish rate** — daily count of `auto_published` + `human_approved` transitions.
- Panel 6: **Staleness gauge per commodity** — days-since-last-Tier-1, colored per threshold.
- Panel 7: **p95 dashboard load time** — from ALB access logs.
- Panel 8: **Fargate task CPU/memory** — for capacity planning.

### 13.4 Alarms mapped to the 8 alerts

The 8 alerts in Requirements FR-ALERT-1..7 (technically 7 alerts; the 8th is the correlated deep-link "resolved" ack). Mapping:

| Alarm | Metric / trigger | CloudWatch alarm | Alert type | Severity |
|---|---|---|---|---|
| A1 HIGH forecast published | `forecasts.review_status` transitions to `auto_published` AND `badge=HIGH` | EventBridge rule on RDS `INSERT`-like via CDC OR emitted by C.6 via SNS | FR-ALERT-4 | info |
| A2 Staleness | `StalenessDays[commodity] > threshold` for 1 hour | CloudWatch metric alarm | FR-ALERT-2 | warn |
| A3 Ingestion 3-consecutive-fail | `SELECT` on `ingestion_runs` last 3 for source all failed | worker emits metric `IngestionConsecutiveFailures{source_id}` | FR-ALERT-3 | critical |
| A4 INR/NPR peg break | forex ingestion writes `abs(rate/100 - 1.60) > 0.02` | metric alarm | FR-ALERT-5 | critical |
| A5 DGFT-notice match | C.3 emits SNS on match | direct SNS publish | FR-ALERT-6 | warn |
| A6 LLM cost overrun | daily `SUM(cost_usd) > 8` | scheduled Lambda queries `llm_calls`, emits metric, alarm | FR-ALERT-7 | warn |
| A7 Review-queue depth | `depth > 10 for 48h` | CloudWatch metric alarm | (support NFR-MAINT-1) | warn |
| A8 Anthropic 5xx error rate | `LLMCallErrorRate > 20% for 15 min` | CloudWatch metric alarm | (support NFR-AVAIL-3) | critical |

All alarms → SNS topic `nepricer-alerts` → Telegram Lambda + email subscribers.

### 13.5 Distributed tracing (post-MVP)

At MVP: correlation ID propagation is sufficient. Post-MVP: OpenTelemetry SDK on API and worker containers, exports to AWS X-Ray. Documented in NFR-OBS follow-up.

---

## 14. Rejected Design Options

Explicit rejection paragraphs for major alternatives considered — recorded here so the design cannot silently regress to them.

### 14.1 Bedrock AgentCore-first orchestration

**Rejected.** AgentCore Runtime (GA 2026-06-18) is genuinely attractive — framework-agnostic, consumption-billed at $0.0895/vCPU-hour with idle-time free, zero-ops. It COULD host LangGraph. However, at MVP scale (Fargate always-on runs ~2 focused hours/day of work but has to be online 24/7 for SQS long-poll), Fargate at $18–35/month is cheaper than AgentCore at typical utilisation. More importantly, self-hosted LangGraph is easier to iterate on in Cloud9/local docker-compose; AgentCore's opinionated boundaries would slow the extraction/reconciliation prompt tuning loop that dominates Sprints 3–4. **Revisit AgentCore Runtime post-MVP (Month 3+)** if we want to eliminate ops and can accept ~30% cost premium. Documented in Requirements §12 (out of scope MVP) and workflow-plan §7 deferrals.

### 14.2 CrewAI orchestration

**Rejected.** CrewAI's role-based crew abstraction (Agent → Role → Task) is optimised for collaborative content/research agents, not deterministic scheduled data pipelines. Reports of runtime opacity when debugging failures (research 03-§1.3 citations). Our pipeline has 8–9 well-known nodes on a schedule — LangGraph's state-graph model fits directly; CrewAI would force us to model "roles" that don't correspond to anything in the domain.

### 14.3 Airflow (or Prefect) orchestration

**Rejected.** Airflow / Prefect are DAG-oriented batch schedulers. They CAN drive our pipeline, but each brings a control plane (Airflow web + scheduler + workers; Prefect Cloud subscription) that adds a second always-on system to operate. EventBridge Scheduler + SQS + a single Fargate worker running LangGraph is functionally sufficient at 10–20 scheduled jobs/day, and reuses AWS infra we're already paying for. Airflow is worth revisiting only if we scale beyond ~200 scheduled ingestion runs/day AND need DAG-level dependency management the current setup doesn't support.

### 14.4 MongoDB-first (or any document-store) data layer

**Rejected.** Our workload is heavily relational: `price_facts` joins `sources_registry`, `grade_taxonomy`, and `forecasts`; conflicts reference arrays of `price_fact_ids`; backtests join facts and event_calendar with point-in-time filters. Postgres 16 handles this natively with strong indexes and mature partitioning (`pg_partman`) + vector search (`pgvector`) — one database, one operational surface. A MongoDB-first design would require either duplicating relational data or paying join cost at the application layer. Not justified. Also, RDS Postgres is available on the AWS free tier for the first year, further tilting cost analysis.

### 14.5 Self-hosted Llama (or any embedded LLM)

**Rejected.** Self-hosting a Llama-70B-tier model requires GPU compute ($400–$1,500/month at minimum viable spec) — instantly blowing the $200/month MVP budget (NFR-COST-1). Smaller models (Llama-3.1-8B) can be run on CPU or a small GPU but produce materially worse extraction and reasoning quality on Nepali-language edge cases and cross-species disambiguation (Amomum vs Elettaria), which is the highest-stakes correctness requirement (FR-EXT-2, FR-FCST-11). Anthropic Sonnet 4.6 + Haiku 4.5 via direct API at ~$100/month blended cost is strictly cheaper AND strictly better for our specific task. Documented in research 03-§2 and Requirements §7.

### 14.6 Streamlit dashboard (research recommendation)

**Not the chosen design.** Research 03-§7 recommends Streamlit as the MVP dashboard for a solo-operator internal tool. Requirements v1.0 §4.9 also references Streamlit. **However, the user's overall task explicitly locks Next.js 15 as the dashboard.** This application design honours the user's explicit lock (workflow-plan §7 flagged this divergence). The rejected Streamlit path is preserved here because it is documented as the cheaper, simpler alternative — if Sprint 6 (dashboard) blows its 14-person-day estimate, the fallback is a Streamlit dashboard exposing the same FastAPI endpoints as an emergency backup UI. Post-MVP evolution to Next.js is the documented Streamlit-migration path.

---

## 15. Open Design Questions (deferred to Functional Design in Construction phase)

The following are deliberately unresolved at Application Design and belong to per-unit Functional Design during Construction:

1. **Final wording of the Extraction Agent system prompt** — §6.1 fixes the STRUCTURE (blocks A–I) and RULES the prompt must contain. Exact wording, few-shot example selection, and prompt-template versioning-and-eval workflow are Sprint 3 concerns.

2. **Final wording of the Reconciliation Agent system prompt** — §6.2 defines contract; wording iteration happens against real conflict data in Sprint 3–4.

3. **Final wording of the Forecasting Agent system prompt (Layer B)** — §6.3 defines the structural constraints and anti-confusion clause; wording iteration is a Sprint 4 concern with backtest-gated verification.

4. **Exact confidence-formula weights (FR-FCST-7)** — the design fixes the FIVE subscores and their weights (freshness 0.30, corroboration 0.25, conflict_penalty 0.15, analogue_backtest 0.15, layer_agreement 0.15) and the geometric-mean aggregator. The precise mathematical shape of each subscore (e.g., is `freshness_score = max(0, 1 - days_stale/threshold)` linear? or `= exp(-days_stale/threshold)` exponential?) is a Sprint 4 Functional Design decision, backtest-gated.

5. **Final Kathmandu Post URL regex patterns** — the ingestion adapter for Kathmandu Post (`kathmandupost.com/money/YYYY/MM/DD/slug`) requires URL discovery and keyword-filter regexes. Sprint 2 Functional Design owns the exact regex + a fixture-based test.

6. **Per-commodity conflict divergence thresholds** — §6.2 fixes an initial set (Cardamom > 10%, Ginger > 15%, Amriso > 20%) but these are TENTATIVE. Priya's first 30 days of live conflict data will inform whether they're calibrated correctly. Sprint 5–6 Functional Design tuning.

7. **Adversarial-pass "materially compelling" threshold** — FR-FCST-12 downgrades confidence by 0.15 if the counter-argument is "materially compelling". The exact judging criterion (is it a Sonnet self-judge? a separate reconciler pass? a fixed keyword-based test?) is deferred. Sprint 4 Functional Design.

8. **Kalimati Excel workbook parsing details (FR-ING-5)** — the annual Excel workbooks (2080, 2081, 2082 BS) have varying sheet layouts. Sprint 2 Functional Design owns the openpyxl parser + Bikram Sambat → Gregorian date conversion logic.

9. **Bikram Sambat calendar conversion** — Nepal government sources use Nepali BS dates. A conversion library (`nepali-datetime`) is chosen but the wrapping API in `nepricer.util.dates` needs designing.

10. **Layer A rule format v1** — §6.3 lists the ~25 structural rules from research 04-§3.1 informally. Rule engine implementation (YAML DSL? Python decorators? SQL-based? — currently biased toward a YAML DSL with a Python evaluator) is Sprint 4 Functional Design.

11. **Prompt caching block granularity** — cache markers are at "system prompt + tool schema + grade taxonomy digest" granularity per §6.1; the exact block boundaries for the 1-hour TTL vs 5-min ephemeral cache are tuning work in Sprint 3.

12. **Cloudflare Access user identity → `human_review_actions.actor` field format** — currently anticipated to be the email in the JWT `sub` claim. If Access is misconfigured to return only a user_id, the audit trail loses human-readability. Sprint 6 Functional Design.

13. **CDC vs polling for the "HIGH forecast published → alert" trigger** — CDC via `pg_logical` is elegant but adds RDS parameter-group changes; simpler alternative is C.6 emitting the SNS directly. Sprint 4 Functional Design owns the choice.

14. **Backtest cache-key design** — §9.5 mentions caching LLM outputs during CI backtests keyed on `(event_id, prompt_template_version, rule_set_hash, model)`. Exact hash algorithm and cache invalidation rules are Sprint 5 Functional Design.

15. **Post-MVP: pgvector embedding population strategy** — §7.14 leaves the column created but unused. When the analogue-retrieval feature is turned on, backfill of embeddings for the article corpus needs a batched job design.

**None of these open questions block MVP shipping.** They are all sized to fit inside the per-unit Sprint Functional Design step in the Construction phase.

---

## Traceability audit — every component maps to at least one FR

| Component | Primary FRs covered |
|---|---|
| C.1 Infra Foundation | NFR-SEC-1/4/5/6, NFR-MAINT-1/2/3, NFR-AVAIL-1, NFR-COST-1 (fixed floor) |
| C.2 Core Schema and Fact Store | FR-FS-1/2/3/4/5, FR-EC-1/2/4, FR-EXT-6, NFR-OBS-2/3, NFR-SEC-2 |
| C.3 Ingestion Agent | FR-ING-1/2/3/4/5/6/7/8/9/10/11/12/13/14/15, NFR-RATE-1/2/3, NFR-OBS-3, NFR-PERF-3 |
| C.4 Extraction Agent | FR-EXT-1/2/3/4/5/6/7, FR-EC-3, FR-FCST-11, NFR-OBS-1 |
| C.5 Reconciliation Agent | FR-REC-1/2/3/4, FR-HRG-4, NFR-OBS-1 |
| C.6 Forecasting Agent | FR-FCST-1/2/3/4/5/6/7/8/9/10/11/12, FR-HRG-1/2, NFR-COST-3, NFR-PERF-1, NFR-OBS-2 |
| C.7 Backtest Harness | FR-BT-1/2/3/4/5/6, FR-FS-4 |
| C.8 Dashboard and API | FR-DASH-1/2/3/4/5/6/7/8/9/10, FR-HRG-5, FR-ADMIN-1/2/3/4/5, FR-EC-3/4, NFR-PERF-2, NFR-SEC-3 |
| C.9 Alerting and Ops | FR-ALERT-1/2/3/4/5/6/7, FR-ADMIN-3/4/5, NFR-OBS-1/2/3/4, NFR-MAINT-1 |

Every FR from Requirements §4.1–4.11 is covered by at least one component. See §16 for the gap analysis.

---

## 16. FR Gap Analysis

Reviewing requirements.md §4.1–4.11 against this design:

### 16.1 FRs FULLY addressed

All FRs listed in the traceability audit above are fully addressed with concrete component responsibility, interface, and encoded business rules.

### 16.2 FRs PARTIALLY addressed (gap flagged)

**FR-EC-6 (Ramadan lunar-adjusted trigger)** — §8.2 documents the annual `hijri-converter` job that populates T-30 rows for the next 5 years. The exact library version (`hijri-converter` 2.3.x vs `hijriconverter` — spellings vary) and edge-case handling for years where Ramadan spans a Gregorian year-boundary is deferred to Sprint 4 Functional Design. Not a design gap — an implementation detail.

**FR-BT-3 (rule versioning pinned via `effective_at`)** — §9.1 documents rule/calendar version pinning via `effective_at` + `superseded_at`. However, the rule engine's storage format (currently biased YAML DSL) is Open Design Question #10 (§15). If rules end up in Postgres rather than YAML, `effective_at` is trivial; if YAML, we need a git-sha-based version pin. Deferred to Sprint 4.

### 16.3 FRs NOT fully addressed by this design (true gaps)

After systematic review, **one true gap** is identified:

**FR-HRG-6 (No automated trading; all execution manual)** — This design does not have any automated-trading code paths (by construction — none of the 9 components has any "execute trade" method). The absence IS the compliance. However, per the note in user-stories.md §Traceability, "A negative capability need not have a positive story" — but Application Design SHOULD state the negative capability explicitly. **This design does so** in §1.3 (Key design principles item 4: "Human gate on actionable forecasts") and §14.5 (implicitly, by not proposing any broker integration). Consider this NON-gap-but-worth-explicit-note: no component owns trading integration; if any Sprint 6+ code review introduces a broker API call, that PR must be rejected. Documented as a permanent guardrail.

Beyond that, three FR-adjacent items from user-stories.md §Traceability audit that were flagged as "true gaps requiring new stories" are addressed by this design:

1. **FR-ING-12 (raw payload archival as cross-cutting concern)** — addressed as a first-class responsibility of C.3 (§3, "raw payload immutability" business rule) with S3 bucket policy denying overwrite, versioning enabled, and content-hashed keys. Every fact row's `raw_snapshot_s3` field is a first-class column in `price_facts` (§7.5).

2. **FR-HRG-2 (conflict_flag=true forecasts require human review regardless of confidence)** — addressed as an explicit business rule in C.6 (§3): "Route to review queue (FR-HRG-1): confidence ≥ 0.75 → `review_status='pending_review'`. Also (FR-HRG-2): `conflict_flag=true` → always review, regardless of confidence." Encoded in the forecast_store write logic.

3. **FR-ING-6 (NRB Forex daily ingestion)** — addressed as an owned FR of C.3 in §3 (external dependencies list explicitly includes NRB Forex API `nrb.org.np/api/forex/v1/rates`). US-8.4 (INR/NPR peg alert) is fed by these facts via FR-ALERT-5 wired to C.9.

**Summary: no true gap in FR coverage requiring a design revision.** The remaining open items are Functional Design details deferred by construction, not design gaps.

---

*End of Application Design Document. Awaiting user approval before Units Generation phase.*
