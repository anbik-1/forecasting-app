# Units Generation — Nepal Cash-Crop Price Forecasting Agent System (`himalayan-arb`)

**Version:** 1.0 (for approval)
**Date:** 2026-07-04
**Author:** Delivery Architect (AI-DLC Inception, Units Generation stage)
**Status:** Awaiting user approval before CONSTRUCTION PHASE begins
**Input artifacts (validated):**
- `aidlc-docs/inception/requirements/requirements.md` v1.0 (60+ FRs, 20+ NFRs, traceability matrix)
- `aidlc-docs/inception/user-stories/user-stories.md` v1.0 (63 stories, 25 MVP-Must)
- `aidlc-docs/inception/plans/workflow-plan.md` v1.0 (9-unit sprint plan, 8-sprint timeline)
- `aidlc-docs/inception/application-design/application-design.md` v1.0 (9 components, migration-ready schema)
- `.kiro/aws-aidlc-rule-details/inception/units-generation.md` (AI-DLC format spec)

**Verdict on the 9 units proposed by Application Design:** All 9 units are validated and carried forward WITHOUT split or merge. Justifications for each retained boundary are given in §2 per unit, and the "considered-but-rejected" splits are enumerated in §2.0 below. Repository root layout (§3) is aligned to the user-specified mono-repo shape (`backend/ worker/ frontend/ infra/ shared/ migrations/ tests/ scripts/`), which differs from the mono-package `backend/` shape in Application Design §11.1 — the divergence and its rationale are explained in §3.

**Locked stack decisions carried in (unchanged from workflow-plan):**
- Orchestration: **LangGraph 0.6.11** self-hosted on AWS Fargate.
- LLMs: **Anthropic direct API** — Claude Sonnet 4.6 (reasoning/reconciliation), Claude Haiku 4.5 (extraction).
- Database: **Postgres 16 on RDS** with `pgvector` 0.8.x + `pg_partman` 5.x + `pgcrypto`.
- Frontend: **Next.js 15** (app router) + React 19; backend **FastAPI 0.114.x**.
- Infra as code: **AWS CDK v2 Python** (`aws-cdk-lib ≥ 2.150`); region `us-east-1`.
- Backend language: **Python 3.12**; frontend runtime: **Node.js 20**.
- Realistic accuracy target: **58–68% directional hit-rate** on 1w+2w horizons (Cardamom Bold, Ginger Dried A anchors); 55% is the hard MVP floor.

---

## 1. Unit Overview Table

| ID | Name | Tier | Effort | Dependencies | Primary FRs / NFRs covered | Acceptance-gate summary |
|---|---|---|---|---|---|---|
| **U1** | Infra Foundation | infra | M (5–8 pd) | — | NFR-SEC-1/4/5/6, NFR-MAINT-1/2/3, NFR-AVAIL-1, NFR-COST-1 (fixed floor) | `cdk deploy` on a fresh AWS account succeeds ≤ 30 min; first-week AWS bill ≤ $5; RDS private, S3 immutable, GitHub OIDC deploy role wired. |
| **U2** | Core Schema & Migrations | data | M (5–7 pd) | U1 | FR-FS-1..5, FR-EC-1/2/4, FR-EXT-6, NFR-OBS-2/3, NFR-SEC-2 | All Alembic migrations run; seed data loaded (grade taxonomy 8 rows, sources_registry ≥ 15 rows, event_calendar ≥ 10 active); PIT indexes verified; UPDATE/DELETE revoked on ledger tables. |
| **U3** | Ingestion Agent | agent+data | L (10–14 pd) | U1, U2 | FR-ING-1..15, NFR-RATE-1/2/3, NFR-OBS-3, NFR-PERF-3 | 5 consecutive successful Spices Board runs; `robots.txt` violations = 0 over 7d; S3 replay-fetch works; denylist enforced; DGFT keyword-match drafts event_calendar rows. |
| **U4** | Extraction Agent | agent | L (10–12 pd) | U1, U2, U3 | FR-EXT-1..7, FR-EC-3, FR-FCST-11 (prompt anti-confusion), NFR-OBS-1 | ≥ 85% precision on 50-snippet hand-labeled Nepali test set (≥ 90% at Sprint 8); Amomum-vs-Elettaria unit test green; cascade unit test green; p95 extraction cost < $0.02. |
| **U5** | Reconciliation Agent | agent | M (5–7 pd) | U1, U2, U4 | FR-REC-1..4, FR-HRG-4, NFR-OBS-1 | Injected two conflicting cardamom Bold quotes → conflict row appears → Sonnet AI-proposed resolution within 1h → anchor-grade routes to `pending_human`; rationale cites specific fact IDs. |
| **U6** | Forecasting Agent | agent | L (10–14 pd) | U1, U2, U4, U5 | FR-FCST-1..12, FR-HRG-1/2, NFR-COST-3, NFR-PERF-1, NFR-OBS-2 | First live cardamom Bold 1w + 2w forecasts with ≥ 3 evidence-fact-IDs; confidence formula unit-tested; adversarial pass stored at confidence ≥ 0.6; defer-to-baseline behavior verified; freshness gate triggers FLAT on stale Tier-1. |
| **U7** | Backtest Harness | ops | L (8–12 pd) | U2, U6 | FR-BT-1..6, FR-FS-4 | **HARD GATE.** 12-event PIT replay produces 6 metrics/event; leakage-diff test asserts materially different output; aggregate directional hit-rate ≥ 55%; CI regression job wired at 5pp threshold. |
| **U8** | Dashboard & API | ui | L (10–14 pd) | U1, U2, U5, U6 (+ U3/U4 read paths) | FR-DASH-1..10, FR-HRG-5, FR-ADMIN-1..5, FR-EC-3/4, NFR-PERF-2, NFR-SEC-3 | Operator can log in, drill forecast → evidence facts → S3 raw snapshot; Review Queue single-action approve/reject works end-to-end; p95 page load ≤ 3s; unauthenticated → 401. |
| **U9** | Alerting & Ops | ops | M (5–7 pd) | U1, U2, U3, U5, U6, U8 | FR-ALERT-1..7, FR-ADMIN-3/4/5, NFR-OBS-1..4, NFR-MAINT-1 | Test Telegram alert reaches operator within 60s; 7 alert types unit-tested; kill-switch halts scheduled worker runs; LLM cost dashboard live; ops runbook ≤ 5 pages. |

**Total effort estimate:** 68–101 person-days across 9 units. This aligns with workflow-plan.md's 8-sprint / 15–25 hrs/week solo-operator commitment.

---
## 2. Unit Detail

### 2.0 Splits and merges considered, and why the 9-unit shape is retained

Application Design proposed 9 units (C.1–C.9) mapping 1:1 to workflow-plan.md's U1–U9. Before locking, the following split/merge candidates were evaluated:

- **Split U6 Forecasting into U6a (Rule Engine + Baseline) + U6b (LLM Reasoner + Confidence Formula + Adversarial + Anchor-Spread).** *Rejected.* The confidence formula (FR-FCST-7) spans Layer A/B/C outputs; separating the deterministic rule engine from the LLM reasoner would fragment ownership of the layer-agreement subscore and the defer-to-baseline gate (FR-FCST-6). Layer A + B + C + D are deployed as one LangGraph subgraph inside a single Fargate task; no independent deployment benefit. Workflow-plan Sprint 4 treats U6 as a single deliverable. **Retained as one unit.**
- **Split U3 Ingestion into U3a (Framework / Scheduler / Rate Limiter) + U3b (Source Adapters).** *Rejected.* The `SourceAdapter` protocol, `aiolimiter` bucket pool, `robots.txt` gate, and denylist are tightly coupled to each adapter's implementation. Sprint 2 explicitly ships cardamom Tier-1 adapters together with the framework; Sprint 7 adds ginger + amriso adapters (MVP-vs-Post-MVP split expressed as a phased scope within U3, not as separate units). **Retained as one unit.**
- **Merge U5 Reconciliation into U4 Extraction.** *Rejected.* U4 uses Haiku 4.5 (extraction phase, cost-optimised); U5 uses Sonnet 4.6 (reasoning, cost-heavier). Distinct NFR profiles (per-call cost budgets, prompt cache boundaries) and distinct trigger cadences (extraction: on-article; reconciliation: nightly + event-driven). Merging would obscure the Sprint 4 human-review-gate acceptance test for anchor-grade conflicts. **Retained as separate units.**
- **Merge U9 Alerting & Ops into U1 Infra Foundation.** *Rejected.* U1 ships in Sprint 1 (before any application code exists to alert on); U9 ships in Sprint 7 (after ingestion, extraction, forecasting, and dashboard exist). Alerting depends on the semantic content of `llm_calls`, `ingestion_runs`, `forecasts`, and `human_review_actions` tables — none of which exist at U1 time. Kill-switch (US-9.4) also depends on the LangGraph worker's ability to honour the SSM parameter check — a runtime concern, not an infra concern. **Retained as separate units.**
- **Introduce a U0 "Shared Library / Repo Scaffold" unit.** *Rejected.* The user-specified `shared/` directory (§3 below) contains models (Pydantic + SQLAlchemy), prompts (versioned Python modules), and source-registry seed data — each of which has a natural owner (U2 for models + seed data; U4/U5/U6 for prompts of their respective agents). Creating a separate U0 would fragment ownership and force premature stubs. Instead, U2 owns the `shared/` directory structure and the models submodule at Sprint 1; other units contribute their prompts into `shared/prompts/` during their respective sprints. This is explicit in §6 (Cross-cutting concerns) below.

**Conclusion:** the 9-unit shape is preserved. All acceptance gates are testable. No directory-ownership conflict exists (§3 audit).

---

### U1: Infra Foundation

**Purpose.** Stand up and version-control all AWS baseline resources so subsequent units deploy on `git push`. Provide the CDK constructs, IAM roles, network topology, RDS instance, S3 buckets, SQS/EventBridge messaging spine, ECR repositories, Secrets Manager slots, CloudWatch log groups, and GitHub Actions OIDC deploy role. Nothing in this unit is agent-aware — it is pure infra scaffolding.

**Scope IN.**
- CDK Python app skeleton with stack modules: `network`, `data`, `compute`, `scheduler`, `secrets`, `observability`, `auth`.
- 1 VPC (10.0.0.0/16) in `us-east-1`, 2 private subnets + 1 public subnet for ALB, **no NAT gateway** (cost — SG-restricted egress via Internet Gateway for whitelisted external hosts).
- RDS Postgres 16 (`db.t4g.micro`, Single-AZ, 20 GB gp3 autoscaling to 100 GB, PITR 7-day, encryption enabled with AWS-managed KMS).
- S3 buckets with content-hashed-key layout, versioning, bucket-owner-enforced ownership, SSE-S3 encryption, 24-month lifecycle for raw snapshots + 60-month for backtest reports.
- ECS Fargate cluster `nepricer` + task-definition templates for `nepricer-api` (0.5 vCPU / 1 GB) and `nepricer-worker` (1 vCPU / 2 GB); ECR repositories `nepricer-api`, `nepricer-worker`, `nepricer-frontend`.
- EventBridge Scheduler group `nepricer-schedules`; SQS main + DLQ queues for `nepricer-ingest`, `nepricer-extract`, `nepricer-forecast`; DLQ 14-day retention; `maxReceiveCount=3`.
- Secrets Manager placeholder slots for the 8 secrets enumerated in App Design §12.1 (populated by ops, not by CDK).
- CloudWatch log groups per service; CloudTrail on Secrets Manager access.
- ALB in the public subnet; SG only accepts traffic from Cloudflare IPs.
- Cloudflare Tunnel connector as a sidecar in the API task.
- GitHub Actions OIDC federation role `nepricer-github-oidc-deployer`, trust policy scoped to `repo:<org>/himalayan-arb:ref:refs/heads/main`.
- Local docker-compose bootstrap for developer parity (Postgres 16 + LocalStack 3.7 for S3/SQS/Secrets/SNS/EventBridge).
- `.github/workflows/deploy.yml` skeleton that runs `cdk deploy nepricer-prod` on push to main.

**Scope OUT.**
- No RDS parameter group tuning specific to `pg_partman` shared_preload_libraries (that lives in U2 — a schema-level concern).
- No table DDL, no migrations, no seed data (U2 owns all of that).
- No CloudWatch alarms with thresholds (U9 owns alarm wiring; U1 creates the log groups only).
- No SNS topics or Telegram-relay Lambda (U9).
- No Fargate task images built (each downstream unit owns its Dockerfile).
- No auth-application-level logic (U8 owns the Cloudflare Access JWT middleware; U1 provisions only the Tunnel connector and the Access application-shell resource).
- No Langfuse container (U9 wires it as a sidecar of the API task at Sprint 7).

**Requirements traceability.**
- NFRs owned: NFR-SEC-1 (Secrets Manager slots exist), NFR-SEC-4 (RDS private, no public endpoint), NFR-SEC-5 (CloudTrail on Secrets access), NFR-SEC-6 (SG-restricted egress, no NAT), NFR-MAINT-1 (single AWS surface), NFR-MAINT-2 (cold-recreate ≤ 30 min), NFR-MAINT-3 (OIDC deploys, no static keys), NFR-AVAIL-1 (Single-AZ accepted at MVP), NFR-COST-1 (fixed floor ≤ $50/mo verified by first-week bill).
- User stories delivered: US-10.5 (Bedrock fallback path — env-var switch is provisioned at infra level; app-code toggle is U4/U5/U6).

**Owns.**
- CloudFormation stacks: `nepricer-network`, `nepricer-data`, `nepricer-compute`, `nepricer-scheduler`, `nepricer-secrets`, `nepricer-observability`, `nepricer-auth`.
- S3 buckets: `nepricer-raw-snapshots-<account>-us-east-1`, `nepricer-backtest-reports-<account>-us-east-1`, `nepricer-cdk-bootstrap-<account>-us-east-1`.
- SQS queues + DLQs (six queues total).
- EventBridge Scheduler rules for baseline (empty at this stage; per-source rules added in U3).
- Secrets Manager secret ARNs (empty values at deploy time; populated by operator).
- IAM roles: `nepricer-github-oidc-deployer`, `nepricer-api-task`, `nepricer-worker-task`, `nepricer-api-execution`, `nepricer-worker-execution`.

**Consumes.**
- External — AWS account, GitHub repo, Cloudflare account (API token bootstrap-only).
- Internal — none (U1 is the root of the dependency graph).

**Language / stack.**
- Python 3.12.
- `aws-cdk-lib` ≥ 2.150 (pinned).
- `constructs` ≥ 10.3.
- `boto3` ≥ 1.35 (for post-deploy verification scripts).

**Directory structure (owned by U1).**
```
himalayan-arb/
  infra/
    app.py
    cdk.json
    requirements.txt
    stacks/
      __init__.py
      network.py          # VPC, subnets, SGs, IGW
      data.py             # RDS Postgres 16, S3 buckets, extensions bootstrap
      compute.py          # Fargate cluster, task defs, ALB, ECR
      scheduler.py        # EventBridge Scheduler group, SQS main + DLQ
      secrets.py          # Secrets Manager slot ARNs (empty)
      observability.py    # CloudWatch log groups, CloudTrail
      auth.py             # Cloudflare Tunnel/Access constructs
    tests/
      unit/               # aws-cdk assertions: no-NAT, private-RDS, OIDC-trust-policy
      integration/        # cdk synth + snapshot test
    scripts/
      post-deploy-verify.py  # asserts stack outputs match expected
  docker-compose.yml      # Postgres 16 + LocalStack 3.7 for dev
  .github/workflows/
    deploy.yml            # cdk deploy on push to main
```

**External libraries (pinned).**
```
aws-cdk-lib==2.150.0
constructs>=10.3,<11.0
boto3>=1.35,<2.0
cdk-nag>=2.28,<3.0        # security lint on CDK output
pytest>=8.3,<9.0
```

**Interface contracts.**
- **Consumed by U2:** RDS endpoint DNS + credentials ARN via `nepricer-data` stack CloudFormation export. U2 receives `RdsEndpoint`, `RdsPort`, `DbCredentialsSecretArn` as SSM parameters `/nepricer/rds/{endpoint,port,secret-arn}`.
- **Consumed by U3–U9:** VPC ID, private subnet IDs, Fargate SG ID, ALB DNS, S3 bucket ARNs, SQS queue URLs, Secrets Manager ARNs — all exported as CloudFormation cross-stack refs and mirrored to SSM parameters under `/nepricer/*`.
- **Consumed by CI/CD (GitHub Actions):** OIDC role ARN `arn:aws:iam::<account>:role/nepricer-github-oidc-deployer`.

**Failure isolation.** If U1 fails, no downstream unit can deploy; this is the root failure mode. Failures are contained by CloudFormation transactional rollback — a broken deploy never leaves partial live state. Local `docker-compose.yml` remains usable independently of AWS state, so downstream unit development can continue against LocalStack while U1 is being fixed.

**Test strategy.**
- **Unit tests:** target ≥ 80% coverage. CDK assertions using `aws_cdk.assertions.Template.from_stack(...)` — assert no NAT gateway resource, RDS has no public endpoint, Secrets Manager rotation config exists, OIDC trust policy is scoped to a single ref.
- **Integration tests:** `cdk synth` on a fresh AWS account (a scratch sub-account used only for stack verification), followed by `cdk destroy`.
- **`cdk-nag` security scan:** all Level-2 findings must be resolved or explicitly suppressed with a written justification.
- **Backtest inclusion:** N/A — infra unit contributes no historical event.

**Acceptance gate (concrete checklist).**
- [ ] `cdk deploy` on a fresh AWS account succeeds in ≤ 30 minutes.
- [ ] `cdk destroy` completes cleanly (no orphaned resources; verified by `aws cloudformation describe-stacks --status-filter DELETE_COMPLETE`).
- [ ] RDS Postgres 16 instance running in a private subnet; `nslookup` from outside VPC returns no address; connection from Fargate SG succeeds.
- [ ] S3 raw-snapshots bucket has: versioning enabled, bucket-owner-enforced ownership, SSE-S3 encryption, `s3:PutObject` denies overwrite for existing keys (verified by scripted test).
- [ ] GitHub Actions OIDC role trust policy asserts `sub == repo:<org>/himalayan-arb:ref:refs/heads/main`.
- [ ] Secrets Manager: 8 secret ARNs exist (placeholders with empty JSON `{}`), audited by `aws secretsmanager list-secrets --filters Key=name,Values=nepricer/`.
- [ ] CloudTrail is enabled on the account; a canary `GetSecretValue` call appears in the CloudTrail log within 15 minutes.
- [ ] `cdk-nag` output has zero unresolved Level-2 findings.
- [ ] First-week AWS bill snapshot ≤ $5 (proves fixed floor).
- [ ] `docker-compose up` on a developer's laptop stands up Postgres 16 + LocalStack 3.7; `curl http://localhost:4566/_localstack/health` returns 200.

**Estimated LOC + time.** ~1,500–2,000 lines of CDK Python + ~300 lines of tests + docs. 5–8 person-days (M).

**Risks specific to this unit.**
1. **CDK v2 Python learning curve** if the operator is new to CDK — mitigation: use AWS reference implementations and cdk-nag examples; keep constructs minimal.
2. **RDS parameter group / `pg_partman` shared_preload_libraries interaction** — `pg_partman` requires a specific `shared_preload_libraries` setting. Mitigation: bake the parameter group into `nepricer-data` at U1 and test extension load in Sprint 1 (do NOT defer). U2's Sprint 1 acceptance test creates the extension and will fail loudly if U1's parameter group is wrong.
3. **Cloudflare Tunnel connector image drift** — the `cloudflare/cloudflared` image is updated regularly and can introduce breaking config changes. Mitigation: pin to a specific digest, not `:latest`.

---

### U2: Core Schema & Migrations

**Purpose.** Define, deploy, and seed the entire Postgres 16 schema underpinning the fact ledger, forecast store, event calendar, sources registry, LLM audit trail, backtest runs, and human review log. Enforce append-only immutability via DB privileges (not application logic), monthly `pg_partman` partitioning of `price_facts` keyed on `observed_at`, pgvector HNSW indexes for post-MVP embeddings, and point-in-time replay indexes on `observed_at` + `ingested_at`.

**Scope IN.**
- All 13 enums (crop, species, direction, magnitude, horizon, badge, review_status, conflict_status, run_status, event_type, llm_phase, calendar_status, calendar_recurrence).
- All 12 tables from App Design §7: `grade_taxonomy`, `sources_registry`, `articles`, `price_facts` (partitioned), `event_calendar`, `conflicts`, `forecasts`, `ingestion_runs`, `llm_calls`, `backtest_runs`, `human_review_actions`, plus LangGraph checkpointer schema.
- Alembic 1.13.x migration chain (forward-only; rollback contract for last 3 migrations only).
- `pg_partman` monthly-partition template for `price_facts` (`partman.create_parent(...)` invocation as a migration step) + nightly maintenance job cron in the API Fargate task.
- pgvector 0.8.x extension + HNSW index on `articles.body_embedding` (column created, unused at MVP per Application Design §7.14).
- pgcrypto extension for `gen_random_uuid()` and `digest()` (used in `fact_uri` generated column).
- **Append-only enforcement via DB privileges** — `REVOKE UPDATE, DELETE` on all ledger tables from the `nepricer_app` role (App Design §7.15). A nightly `information_schema.table_privileges` audit job asserts this.
- **BEFORE INSERT trigger on `forecasts`** — assert `array_length(evidence_fact_ids, 1) >= 3` AND every referenced fact resolves to a `price_facts` row where `observed_at <= NEW.generated_at`. Rejects insert on violation (FR-FCST-4 defense-in-depth at the DB layer).
- **Grade FK trigger on `price_facts`** — enforces `grade IS NULL OR grade IN (SELECT grade_code FROM grade_taxonomy)`.
- **Seed data:**
  - `grade_taxonomy`: 8 initial rows (CARD_BOLD anchor, CARD_JUMBO 0.93±0.030, CARD_ORDINARY 0.87±0.040, CARD_BADADANA, CARD_CHOTADANA, GIN_FRESH, GIN_DRIED_A anchor, AMR_UNGRADED anchor) plus the `'unspecified'` sentinel row.
  - `sources_registry`: ≥ 15 rows covering Spices Board Large (S1), Agmarknet Ginger (S2), Kalimati homepage (S3), Kalimati Excel (S4), NRB Forex (S5), Kathmandu Post (S6), HimalPress (S7), Nepali Times (S8), Nepal DoC FTS (S9), MoALD annual (S10), DGFT (S11), Tavily search (S12), Rising Nepal (S13), plus 2 spares for post-MVP expansion.
  - `event_calendar`: ≥ 10 active recurring events per App Design §8.2 (cardamom harvest, ginger harvest main + secondary, broom grass harvest, Dashain/Tihar, Diwali, Indian wedding season/winter, Ramadan T-30, Hajj, Christmas export, monsoon onset). Ramadan lunar-adjusted rows are pre-computed for the next 5 years via `hijri-converter` 2.3.x invoked as a one-shot migration script.
- Python module `shared/nepricer_shared/db/` exposing SQLAlchemy 2.x models, session factories, and typed query helpers (`fact_store.query_pit(...)`, `forecast_store.write(...)`, `event_calendar.active_in(...)`).
- CI PII-scan job `pytest tests/security/test_pii_scan.py` — scans schema against a denylist (`email`, `phone`, `passport`, `national_id`, `credit_card`, `ssn`) and fails on any match (NFR-SEC-2).
- Nightly privilege-drift audit job that runs `SELECT * FROM information_schema.table_privileges WHERE grantee='nepricer_app'` and asserts the expected grant set.

**Scope OUT.**
- No ingestion, extraction, reconciliation, forecast, or dashboard logic (owned by U3–U8).
- No CloudWatch metrics or alarms (U9); U2 only creates the tables that U9 will query.
- No embedding backfill code paths (post-MVP; column is created and unused at MVP).
- No LangGraph node code (U3–U6 wire LangGraph around the models exposed here).
- **No changes to `sources_registry.enabled` or `poll_frequency` from application logic at first-boot** — the seed data sets these; runtime toggles come from U8 admin flows.

**Requirements traceability.**
- FRs owned: FR-FS-1 (schema exists), FR-FS-2 (immutability via privileges), FR-FS-3 (retention: 60 months for facts, 24 months for raw snapshots via lifecycle in U1, 12 months for `llm_calls`), FR-FS-4 (PIT index `(observed_at, ingested_at)`), FR-FS-5 (`fact_uri` stable content-hashed URI as generated column), FR-EC-1 (event_calendar schema), FR-EC-2 (≥ 10 seeded active events), FR-EC-4 (append-only with `supersedes`), FR-EXT-6 (`grade_taxonomy` FK and initial rows).
- NFRs owned: NFR-OBS-2 (audit trail schema exists — `llm_calls`, `human_review_actions`), NFR-OBS-3 (`ingestion_runs` schema), NFR-SEC-2 (PII-denylist CI job), NFR-COST-1 (retention aligned to cost-per-GB pricing).
- User stories delivered: US-1.6 (source registry drives ingestion), US-5.1 (event calendar seed content), US-5.2 (≥ 10 recurring events), US-5.4 (Ramadan lunar-adjusted trigger).

**Owns.**
- Tables: `grade_taxonomy`, `sources_registry`, `articles`, `price_facts` (partitioned monthly), `event_calendar`, `conflicts`, `forecasts`, `ingestion_runs`, `llm_calls`, `backtest_runs`, `human_review_actions`.
- Postgres extensions: `pgvector`, `pg_partman`, `pgcrypto`.
- LangGraph schema (via LangGraph's built-in Postgres checkpointer setup — `checkpoints`, `checkpoint_blobs`, `checkpoint_writes` in schema `langgraph`).
- Nightly maintenance jobs: `partman.run_maintenance()` (creates next-month partition, drops > 60-month partitions), privilege-drift audit.
- The `shared/nepricer_shared/models/` submodule (Pydantic + SQLAlchemy models used by all other units).

**Consumes.**
- U1 outputs: `RdsEndpoint`, `RdsPort`, `DbCredentialsSecretArn` from SSM, RDS parameter group with `pg_partman` `shared_preload_libraries`.
- External at build time: none. Alembic runs against the RDS instance provisioned by U1.

**Language / stack.**
- Python 3.12.
- SQLAlchemy 2.0.x (declarative + core).
- Alembic 1.13.x.
- `psycopg[binary,pool]` 3.2.x.
- Pydantic v2 (for the `shared` models exposed as Pydantic-Serializable classes).
- `hijri-converter` 2.3.x (Ramadan seed script).
- `nepali-datetime` (Bikram Sambat → Gregorian conversion helper, deferred to U3 for use, but the utility module is authored here).

**Directory structure (owned by U2).**
```
himalayan-arb/
  migrations/                           # Alembic migration chain
    env.py
    alembic.ini
    versions/
      2026_07_01_0001_initial_schema.py
      2026_07_01_0002_seed_grade_taxonomy.py
      2026_07_01_0003_seed_sources_registry.py
      2026_07_01_0004_seed_event_calendar.py
      2026_07_01_0005_pg_partman_setup.py
      2026_07_01_0006_pgvector_columns.py
      2026_07_01_0007_revoke_ledger_privileges.py
      2026_07_01_0008_forecast_evidence_trigger.py
      2026_07_01_0009_grade_fk_trigger.py
      2026_07_01_0010_ramadan_lunar_seed.py
  shared/
    nepricer_shared/
      __init__.py
      models/                           # SQLAlchemy 2.x models (one file per table)
        __init__.py
        enums.py                        # 13 Python IntEnum/StrEnum mirroring PG enums
        grade_taxonomy.py
        sources_registry.py
        articles.py
        price_facts.py
        event_calendar.py
        conflicts.py
        forecasts.py
        ingestion_runs.py
        llm_calls.py
        backtest_runs.py
        human_review_actions.py
      db/
        __init__.py
        session.py                      # async session factory + engine
        fact_store.py                   # query_pit(), write(), by_commodity()
        forecast_store.py               # write() with evidence guardrail
        event_calendar_store.py         # active_in(), promote_draft()
      util/
        dates.py                        # Bikram Sambat conversion, Ramadan T-30
        hashing.py                      # content_hash() for S3 keys and fact_uri
    pyproject.toml                      # shared library packaging
    tests/
      unit/                             # per-model tests
      integration/                      # against a real Postgres 16 container
  scripts/
    db-seed.py                          # idempotent seed loader (dev + prod)
    db-audit-privileges.py              # nightly privilege drift check
```

**External libraries (pinned).**
```
sqlalchemy>=2.0,<2.1
alembic>=1.13,<1.14
psycopg[binary,pool]>=3.2,<3.3
pydantic>=2.8,<3.0
hijri-converter==2.3.1
nepali-datetime==1.0.9
pytest>=8.3,<9.0
pytest-asyncio>=0.24,<0.25
testcontainers[postgres]>=4.8,<5.0     # for integration tests
```

**Interface contracts.**
- **Provided to U3:** `shared.nepricer_shared.models.sources_registry.SourcesRegistry` (SQLAlchemy row + Pydantic mirror). Fields include `source_id`, `source_slug`, `source_url`, `source_tier`, `poll_frequency`, `rate_limit_rps`, `robots_txt_ok`, `enabled`. Session factory `shared.nepricer_shared.db.session.get_session()`.
- **Provided to U3:** `articles`, `ingestion_runs` insert helpers.
- **Provided to U4:** `price_facts.insert_batch(...)` with post-insert `RETURNING price_fact_id` list; `event_facts` (a view on `price_facts` where `event_type != 'price_quote'`, or a separate table if scope requires — locked to be a view at MVP); `llm_calls.insert(...)`; `grade_taxonomy` read helper.
- **Provided to U5:** SQL view `v_open_conflicts` for the review queue; `conflicts.insert(...)`, `conflicts.update_ai_proposed(...)`.
- **Provided to U6:** `fact_store.query_pit(as_of, commodity, grade, market, freshness_days)`; `event_calendar_store.active_in(commodity, from_date, to_date, as_of_ts)`; `forecast_store.write(forecast)` invoking the pre-insert trigger.
- **Provided to U7:** exact same PIT query wrapper `fact_store.query_pit(...)` used by U6 — this is the sole read path during backtests; direct `SELECT` is forbidden inside backtest code paths and enforced via a lint rule.
- **Provided to U8:** read-only SQLAlchemy sessions + views (`v_pending_review`, `v_review_queue_union`).
- **Provided to U9:** read helpers on `llm_calls` (daily cost aggregation), `ingestion_runs` (consecutive-failure detection), `human_review_actions` (audit trail view).

**Failure isolation.** If U2 fails, no data can flow. Alembic migrations are transactional; a failed migration leaves the DB in the pre-migration state. If the immutability revoke step (migration `0007`) fails, the CI PII-scan and privilege-audit jobs will catch it on the next deploy. If the `forecasts` INSERT trigger fires spuriously, forecast writes are blocked but reads are unaffected — U8 dashboard continues to show the last known forecast state.

**Test strategy.**
- **Unit tests:** target ≥ 90% coverage on `shared/nepricer_shared/`. Test every SQLAlchemy model round-trip; test the PIT query wrapper with fixture data (canonical E9-style leakage scenario); test Ramadan seed script produces correct T-30 dates for 2027–2031.
- **Integration tests:** `testcontainers.PostgresContainer` with Postgres 16 image, run full Alembic upgrade chain, assert (a) all extensions load, (b) `partman.create_parent` succeeds, (c) grants match expected, (d) trigger fires on invalid `forecasts` insert, (e) seed data row counts match expected.
- **Privilege audit test:** query `information_schema.table_privileges`, assert exact grant set matches the target list in App Design §7.15.
- **PII scan test:** load a schema fixture with a fake `email` column; assert the scanner flags it and exits non-zero.
- **Backtest inclusion:** N/A — U2 is a substrate for backtests but does not itself contribute to historical event coverage.

**Acceptance gate (concrete checklist).**
- [ ] `alembic upgrade head` on a fresh Postgres 16 container runs to completion in ≤ 60 seconds.
- [ ] `SELECT COUNT(*) FROM grade_taxonomy WHERE is_anchor=true` returns exactly **3** rows (CARD_BOLD, GIN_DRIED_A, AMR_UNGRADED).
- [ ] `SELECT COUNT(*) FROM sources_registry WHERE enabled=true` returns **≥ 15** rows.
- [ ] `SELECT COUNT(*) FROM event_calendar WHERE status='active'` returns **≥ 10** rows.
- [ ] `SELECT COUNT(*) FROM event_calendar WHERE recurrence='annual_lunar'` returns rows for Ramadan T-30 in 2027, 2028, 2029, 2030, 2031 (5 rows, verified against `hijri-converter`).
- [ ] PIT query `fact_store.query_pit(as_of=NOW(), commodity='large_cardamom')` returns rows filtered by `observed_at < :as_of AND ingested_at < :as_of` — verified by inserting a "future" fact and confirming it is excluded.
- [ ] Attempting `UPDATE price_facts SET price_value=999` as the `nepricer_app` role raises `permission denied for table price_facts`.
- [ ] Attempting `INSERT INTO forecasts` with `evidence_fact_ids = ARRAY['<random-uuid>']` (single element) raises the pre-insert trigger error.
- [ ] `pg_partman` creates the current + next 3 monthly partitions for `price_facts` on first run.
- [ ] pgvector HNSW index exists on `articles.body_embedding` (column type `vector(512)`, index `idx_articles_embedding_hnsw`).
- [ ] PII scan CI job runs green.
- [ ] Privilege-drift audit script exits 0 (no drift) on freshly deployed DB.

**Estimated LOC + time.** ~1,200 lines of Alembic migrations + ~800 lines of SQLAlchemy models + ~500 lines of tests + ~400 lines of typed query helpers. 5–7 person-days (M).

**Risks specific to this unit.**
1. **`pg_partman` on RDS parameter group mismatch** — `pg_partman` requires `shared_preload_libraries='pg_partman_bgw'` in the RDS parameter group (owned by U1). Mitigation: joint integration test in Sprint 1 that runs the extension load migration against the U1-provisioned RDS; fail-fast if the parameter group is wrong.
2. **`hijri-converter` lunar edge cases** — years where Ramadan spans a Gregorian year-boundary need careful handling. Mitigation: the seed script asserts Ramadan 2027 starts on a specific known date (2027-02-17 per public sources); verified against multiple lunar-calendar authorities.
3. **Alembic migration ordering with pgvector + pg_partman** — pgvector must be created BEFORE the `articles` table has its `body_embedding` column; `pg_partman` must be created BEFORE `partman.create_parent` is called on `price_facts`. Mitigation: linear migration numbering (0001–0010) with explicit dependency comments; integration test asserts full upgrade chain works from empty.

---

### U3: Ingestion Agent

**Purpose.** Scheduled and event-driven fetch layer for the entire Source Registry. Enforce per-domain politeness (`aiolimiter` token buckets, `robots.txt` via `urllib.robotparser`, truthful User-Agent), the hard-coded denylist (Twitter/X, Facebook, WhatsApp, `agmarknet.gov.in` direct, e-NAM), content-hashed raw payload archival to S3, and structured logging of every run to `ingestion_runs`. **Does NOT extract structured facts** — hands raw payloads to U4 via `nepricer-extract` SQS.

**Scope IN.**
- LangGraph node `fetch_source(source_id, run_id) -> IngestionRunResult`, invoked from the worker's SQS long-poll loop.
- LangGraph node `list_scheduled_sources(now) -> [source_id]` — reads `sources_registry` and returns due sources.
- `SourceAdapter` Python protocol; per-source adapter classes implementing `fetch()`, `parse_metadata()`, `list_new_urls()` (RSS) or `list_new_records()` (API).
- **Sprint 2 (cardamom Tier-1) adapters:**
  - `SpicesBoardLargeCardamomAdapter` (FR-ING-1 daily + FR-ING-2 415-page backfill).
  - `KathmanduPostAdapter` (FR-ING-7 daily keyword-filtered scrape — cardamom keywords first).
  - `DGFTNotificationAdapter` (FR-ING-10 daily notification monitor).
  - `NRBForexAdapter` (FR-ING-6 daily forex).
- **Sprint 7 (ginger + amriso expansion) adapters:**
  - `AgmarknetGingerAdapter` (FR-ING-3 daily API).
  - `KalimatiHomepageAdapter` (FR-ING-4 daily homepage scrape).
  - `KalimatiExcelBackfillAdapter` (FR-ING-5 annual Excel backfill for 2080/2081/2082 BS).
  - `NepalDoCFTSAdapter` (FR-ING-8 quarterly Customs FTS).
  - `MoALDAnnualAdapter` (FR-ING-9 annual PDF).
  - `HimalPressAdapter`, `NepaliTimesAdapter`, `RisingNepalAdapter` (FR-ING-11 additional news).
- `aiolimiter` 1.1.x per-domain token bucket pool, populated from `sources_registry.rate_limit_rps` at worker startup, refreshed hourly.
- `urllib.robotparser` gate — every URL is checked against the domain's `robots.txt` before fetching (NFR-RATE-3).
- Truthful User-Agent injection: `himalayan-arb/1.0 (contact: ops@nepricer.example.com)` (NFR-RATE-2).
- Hard denylist module (Python constant): Twitter/X, Facebook, WhatsApp, `agmarknet.gov.in` direct, e-NAM. Any adapter attempting these hosts raises `DenylistViolationError` before the network call (FR-ING-15).
- S3 raw-snapshot writer: content-hashed keys `{yyyy}/{mm}/{dd}/{source_slug}/{sha256}.{ext}` (FR-ING-12).
- `ingestion_runs` writer: one row per scheduled or ad-hoc attempt with `status`, `rows_ingested`, `bytes_fetched`, `error_message`, `correlation_id` (NFR-OBS-3).
- SQS long-poll worker loop consuming `nepricer-ingest-main`; on success, enqueues to `nepricer-extract-main` for U4; on 3 receives, message goes to DLQ with a CloudWatch alarm (wired by U9).
- EventBridge Scheduler cron rules per source (created as part of CDK deploy — extends U1's `nepricer-schedules` group with per-source rules).
- Playwright 1.51+ Chromium pool of 1 for JS-rendered pages (Kalimati backup path if homepage fails; DGFT PDF rendering if needed).
- Exponential backoff (`2^n` up to 4 attempts) on HTTP errors; on 3 consecutive full-run failures per source, emit metric that U9 alarms on (FR-ALERT-3).
- **DGFT keyword filter** — HS 0908, 0910, 1401 matches auto-draft a new row in `event_calendar` with `status='draft'`, `recurrence='one_off'`, `event_type='policy'`, plus a `severity=warn` SNS publish that U9 dispatches (FR-EC-3, US-8.5).

**Scope OUT.**
- No LLM tool-calls (U4 owns extraction).
- No structured `price_facts` writes (U4).
- No conflict detection (U5).
- No forecast generation (U6).
- No dashboard views (U8 reads `articles` and `ingestion_runs` but this is a downstream consumer relationship).
- No Twitter/X, Facebook, WhatsApp scraping — hard-denied at the module level.
- No `/price` scraping of Kalimati (requires headless-browser rendering per Ref 02-§2.4; homepage-only at MVP per Assumption A11).
- No adaptive rate limiting — token buckets are per-source, fixed at `sources_registry.rate_limit_rps`; adjustments require an admin toggle via U8.

**Requirements traceability.**
- FRs owned: FR-ING-1..15 (all 15 ingestion FRs).
- NFRs owned: NFR-RATE-1 (per-domain rate limits), NFR-RATE-2 (User-Agent + contact), NFR-RATE-3 (`robots.txt` respected), NFR-OBS-3 (every run logged), NFR-PERF-3 (ingestion p95 duration < 30 min).
- User stories delivered: US-1.1 (rate-limit acceptance), US-1.2 (Spices Board daily), US-1.3 (Agmarknet), US-1.4 (staleness banner data source), US-1.5 (Kalimati homepage), US-1.6 (source registry-driven scheduling), US-1.7 (raw snapshot persistence), US-1.8 (denylist), US-8.2 (3-consecutive-fail alert data source), US-8.5 (DGFT-notice event draft), US-10.6 (ingestion-runs history for admin).
- Partial delivery: FR-EC-3 (draft-event creation on DGFT match; U4 also drafts events on keyword-matched articles; U8 owns the promote-draft-to-active flow).

**Owns.**
- LangGraph nodes: `fetch_source`, `list_scheduled_sources`.
- Source adapter classes (13+ at Sprint 7 completion).
- `aiolimiter` bucket pool module `worker/src/ingestion/rate_limiter.py`.
- Denylist module `worker/src/ingestion/denylist.py`.
- S3 raw-snapshot writer `worker/src/ingestion/snapshot_writer.py`.
- SQS worker loop `worker/src/ingestion/sqs_loop.py`.
- EventBridge cron rules for per-source scheduling (delivered as CDK Python code merged into `infra/stacks/scheduler.py` from U3's PR).
- Playwright Chromium container-image layer (Docker multi-stage build).
- **Updates in-place** (bounded live-state, not append-only): `sources_registry.last_success_at`, `sources_registry.last_error`.

**Consumes.**
- U1 outputs: SQS queue URLs, S3 bucket ARNs, Fargate task ARN, EventBridge Scheduler group ARN, Secrets Manager ARNs for per-source API keys (data.gov.in, Tavily).
- U2 outputs: `sources_registry` (schedule + rate limits), `articles`, `ingestion_runs` writers, `event_calendar` (draft row writer), `grade_taxonomy` (for article keyword filtering by commodity).
- External APIs listed in App Design §3 C.3: `indianspices.com`, `data.gov.in`, `kalimatimarket.gov.np`, `nrb.org.np/api/forex/v1/rates`, `kathmandupost.com`, `himalpress.com`, `nepalitimes.com`, `customs.gov.np`, `moald.gov.np`, `dgft.gov.in/CP/?opt=notification`, `risingnepaldaily.com`, `tavily.com`.

**Language / stack.**
- Python 3.12.
- LangGraph 0.6.11.
- `httpx` 0.27.x async.
- `aiolimiter` 1.1.x.
- `playwright` 1.51+ (Chromium only).
- `beautifulsoup4` 4.12.x.
- `feedparser` 6.x.
- `openpyxl` 3.1.x (Kalimati Excel backfill).
- `python-dateutil` 2.9.x.

**Directory structure (owned by U3).**
```
himalayan-arb/
  worker/
    Dockerfile                          # multi-stage: python:3.12-slim + playwright chromium
    pyproject.toml
    src/
      __init__.py
      main.py                           # entrypoint: SQS long-poll loop
      ingestion/
        __init__.py
        sqs_loop.py                     # long-poll consumer
        graph.py                        # LangGraph state machine for ingestion phase
        rate_limiter.py                 # aiolimiter bucket pool
        denylist.py                     # DenylistViolationError, hostname checks
        robots_gate.py                  # urllib.robotparser wrapper
        snapshot_writer.py              # S3 content-hashed writer
        adapters/
          __init__.py
          base.py                       # SourceAdapter protocol
          spices_board.py               # FR-ING-1, FR-ING-2
          agmarknet.py                  # FR-ING-3
          kalimati_homepage.py          # FR-ING-4
          kalimati_excel.py             # FR-ING-5
          nrb_forex.py                  # FR-ING-6
          kathmandu_post.py             # FR-ING-7 (Sprint 2 cardamom, Sprint 7 ginger keywords)
          nepal_doc_fts.py              # FR-ING-8
          moald_annual.py               # FR-ING-9
          dgft_notifications.py         # FR-ING-10
          himalpress.py                 # FR-ING-11
          nepali_times.py               # FR-ING-11
          rising_nepal.py               # FR-ING-11
        event_drafter.py                # DGFT keyword -> event_calendar draft row
    tests/
      unit/
        test_denylist.py                # US-1.8 hard-fail before network
        test_rate_limiter.py            # aiolimiter per-domain caps
        test_robots_gate.py             # US-1.1
        test_snapshot_writer.py         # content-hash uniqueness
        adapters/                       # one test file per adapter, cassette-recorded
      integration/
        test_spices_board_5_day.py      # 5 consecutive daily runs against a golden fixture
        test_dgft_draft_event.py        # keyword match -> event_calendar row
        test_sqs_worker_loop.py         # against LocalStack SQS
  infra/stacks/scheduler.py            # ADDITIONS: per-source EventBridge cron rules (co-owned)
```

**External libraries (pinned).**
```
langgraph==0.6.11
langchain-core>=0.3,<0.4
httpx>=0.27,<0.28
aiolimiter==1.1.0
playwright==1.51.0
beautifulsoup4>=4.12,<5.0
feedparser>=6.0.11,<7.0
openpyxl>=3.1,<3.2
python-dateutil>=2.9,<3.0
lxml>=5.3,<6.0
```

**Interface contracts.**
- **Consumes U1:** SQS `nepricer-ingest-main` URL (env var `INGEST_QUEUE_URL`), S3 bucket ARN (env `RAW_SNAPSHOTS_BUCKET`), Secrets ARNs for API keys.
- **Consumes U2:** SQLAlchemy session factory; row shapes for `sources_registry`, `articles`, `ingestion_runs`, `event_calendar`.
- **Produces to U4:** SQS message on `nepricer-extract-main` with schema `{article_id: uuid, corr_id: str, phase: 'extract'}` after successful `articles` insert.
- **Produces to U9 (via CloudWatch):** metric `IngestionConsecutiveFailures{source_id}` incremented on each failed run, reset on success. U9 alarms on `>= 3`.
- **Produces to U8 (via DB):** `ingestion_runs` rows readable via API `GET /ingestion-runs` (implemented in U8).

**Failure isolation.**
- Source A dark for > staleness window → source A ingestion runs continue backoff-retrying; downstream U6 forecasts for that commodity emit FLAT with `suppressed_reason='tier1_stale'`. Other sources unaffected.
- Denylist violation → hard error before network call; run marked `failed`; no partial S3 write; no `articles` row.
- Playwright OOM → task memory-bounded to 2 GB; Playwright pool of 1 reduces blast radius; U9 alarms on repeated OOM.
- SQS DLQ overflow → U9 alarm fires; operator triages via admin dashboard.
- Kalimati homepage rebuild to SPA → adapter fails-fast with a diagnostic; U9 alerts; raw HTML replay from S3 lets us fix the adapter without losing data.

**Test strategy.**
- **Unit tests:** target ≥ 85% coverage on `worker/src/ingestion/`. Cassette-recorded per-adapter tests using `pytest-httpx` — canonical response fixtures stored in `worker/tests/fixtures/`.
- **Integration tests:** against LocalStack SQS + S3 + a Postgres 16 testcontainer; end-to-end SQS-message → fetch → S3 PUT → `articles` INSERT → extraction-queue enqueue.
- **5-day acceptance test:** run Spices Board adapter 5 times over 5 simulated days against a fixture set; assert 5 successful `ingestion_runs` rows and correct commodity fact counts.
- **`robots.txt` compliance test:** synthetic robots.txt fixture with `Disallow: /price`; assert adapter does not fetch `/price` URL.
- **Denylist test:** attempt to instantiate an adapter targeting `agmarknet.gov.in` direct → raises `DenylistViolationError` at import time.
- **Rate limit acceptance:** synthetic burst of 100 requests to a single domain over 60 seconds; assert `aiolimiter` limits to `rate_limit_rps × 60` requests actually issued.
- **Backtest inclusion:** U3 does not directly contribute historical events, but its raw-snapshot archive is the substrate that U7 replays. All 12 backtest events (E1–E12) reference articles that must be recoverable from S3 via `articles.raw_snapshot_s3`. U3's acceptance includes: for every historical event, at least one article is fetchable and content-hash-verified against the annotated fixture.

**Acceptance gate (concrete checklist).**
- [ ] 5 consecutive daily Spices Board Large Cardamom runs complete successfully; `SELECT COUNT(*) FROM ingestion_runs WHERE source_slug='spices_board_large_cardamom' AND status='success' AND started_at > NOW() - INTERVAL '7 days'` returns ≥ 5.
- [ ] `robots.txt` violation counter = 0 over a 7-day observation window (custom metric `RobotsTxtViolations` on CloudWatch, sum over 7d).
- [ ] Fetch a specific `price_fact_id`'s raw source: `SELECT raw_snapshot_s3 FROM articles WHERE article_id = ...; aws s3 cp $URL -` retrieves the exact HTML bytes that were fetched (content-hash verification).
- [ ] Denylist test: attempting `SpicesBoardLargeCardamomAdapter().fetch(url='https://agmarknet.gov.in/...')` raises `DenylistViolationError`.
- [ ] Rate-limit test: 100 requests to `indianspices.com` over 60 seconds → `aiolimiter` allows at most 30 (`rate_limit_rps=0.5` × 60s).
- [ ] p95 ingestion-run duration < 30 minutes across all sources over trailing 7 days.
- [ ] DGFT keyword-match test: feed a fixture DGFT PDF containing "HS 0908" → assert new `event_calendar` row with `event_type='policy'`, `status='draft'`, `source_url` set to the DGFT URL; SNS message published.
- [ ] Spices Board 415-page archive backfill produces ≥ 4,000 rows in `price_facts` for source=SpicesBoard-Large after full backfill (may span 2 sprints).
- [ ] Kalimati Excel backfill produces ≥ 3 years of Ginger daily rows after successful load of 2080/2081/2082 BS workbooks.
- [ ] Playwright container image builds; a JS-rendered page fetch succeeds against a canary test page.

**Estimated LOC + time.** ~3,500–5,000 lines (13 adapters × ~150–250 LOC each + framework ~1,000 LOC + tests ~1,500 LOC). 10–14 person-days (L). Sprint 2 delivers Sprint-2 sub-scope (~7 pd for cardamom Tier-1); Sprint 7 delivers ginger + amriso expansion (~5–7 pd).

**Risks specific to this unit.**
1. **Source URL structure changes mid-build** — highest DR1 risk from workflow-plan. Mitigation: raw HTML in S3 gives replay-testability; weekly extraction eval on golden HTMLs detects source rebuilds as a precision cliff; adapter fails fast with diagnostic; operator can disable the source via U8 admin toggle while the adapter is patched.
2. **Kalimati homepage rebuild to SPA** (Assumption A11) — mitigation: homepage-only at MVP; if it changes, the fallback is Kalimati Excel backfill (annual cadence, more stable) plus a documented Playwright `/price` scraper as a post-MVP backup.
3. **data.gov.in API-key registration lead time** — Sprint 7 depends on the key being active. Mitigation: apply for the key in Sprint 1 (well ahead); ginger backfill via Kalimati Excel provides a Tier-1 fallback.

---

### U4: Extraction Agent

**Purpose.** Convert raw ingested content (HTML/PDF/JSON in `articles` and S3) into structured, validated, species-disambiguated `price_facts` and event records via **Claude Haiku 4.5** tool-calling with a JSON-schema-enforced output. Enforce the Amomum-vs-Elettaria disambiguation rule (FR-EXT-2), grade normalisation against `grade_taxonomy` (FR-EXT-6), primary-source-id resolution to defeat single-source cascade inflation (FR-EXT-5), event_type classification (FR-EXT-3), `as_of_date` vs `article_published_date` separation with `stale_price_suspected` flag (FR-EXT-4).

**Scope IN.**
- LangGraph node `extract_facts_from_article(article_id) -> ExtractionResult` — dequeues from `nepricer-extract-main`, reads article + raw snapshot, invokes Haiku tool-call, validates output, writes to DB.
- Pydantic v2 tool schemas `PriceFactTool`, `EventFactTool` — matches App Design §6.1 Block H schema.
- System prompt with 9 must-contain blocks (App Design §6.1 A–I) — Role, Amomum-vs-Elettaria disambiguation, grade normalisation table, never-fabricate-numbers, date separation, confidence-by-tier heuristic, primary-source-ID resolution, structured JSON tool output, few-shot examples.
- Prompt template versioning: every prompt stored in `shared/nepricer_shared/prompts/extraction/vN.py`; version string persisted to `llm_calls.prompt_template_version`.
- Prompt cache markers on the STATIC prefix (system prompt + tool schema + grade taxonomy digest, ~4–8k tokens) with 1-hour TTL block boundary.
- JSON-schema output validation: any Haiku response failing validation is rejected, logged with `trace_id`, and produces zero fact rows (US-2.5).
- Amomum-vs-Elettaria guardrail: species tag applied at extraction time; any fact tagged `species='elettaria_cardamomum'` is excluded from Nepal cardamom forecasts (enforced by C.6 query filter in U6).
- Grade normalisation: source grade string → `grade_taxonomy.grade_code` lookup; unknown grade → `unknown_grade_encountered=true` flag on the resulting `price_facts` row + `sources_registry` review-flag (US-2.3).
- `stale_price_suspected` heuristic: `article_published_date - as_of_date > 30 days` → `stale_price_suspected=true`.
- Primary-source-ID resolution: article that quotes another primary source (e.g. "according to FLCEN Chairman") maps `primary_source_id` to the ORIGINAL claim origin (FLCEN), not the reporting article (FR-EXT-5).
- **Draft event creation from extracted event_facts:** keyword-matched news articles (border, quarantine, disease keywords) produce a new `event_calendar` draft row with `event_type ∈ {border, disease, policy}`, `status='draft'`, `created_by='agent:extraction'` (FR-EC-3 secondary path — U3 owns DGFT keyword path; U4 owns news-article keyword path).
- Langfuse SDK 3.x integration: every Haiku call is traced with OTLP export in parallel with the DB `llm_calls` INSERT.
- Model routing: MVP hard-pinned to `claude-haiku-4-5` via config `LLM_EXTRACT_MODEL`; env-var switch `LLM_PROVIDER=bedrock` routes to Bedrock Claude endpoint with identical model IDs (NFR-AVAIL-3 manual failover).
- Token budget check: single-call cap of ~8k tokens; on exceed, skip the article, log `error_message='token_budget_exceeded_on_extract'`, continue the batch.
- Batch mode: extract N articles per LangGraph run; batch size capped at 20 to keep run duration bounded.

**Scope OUT.**
- No fetching of raw content (U3 owns).
- No conflict detection (U5).
- No forecast generation (U6).
- No PDF text extraction library beyond what's needed for DGFT-notice keyword scanning — full PDF ingestion of quarterly Nepal Customs reports is deferred to a scoped adapter in U3 with post-MVP enhancement.
- No Voyage AI embedding generation (post-MVP; the `body_embedding` column stays NULL at MVP).
- No prompt A/B testing framework (post-MVP; MVP has single prompt version per phase).

**Requirements traceability.**
- FRs owned: FR-EXT-1 (structured tool-call output), FR-EXT-2 (Amomum-vs-Elettaria), FR-EXT-3 (event_type classification), FR-EXT-4 (date separation + stale flag), FR-EXT-5 (primary source ID resolution), FR-EXT-6 (grade normalisation), FR-EXT-7 (Haiku 4.5 pinned).
- Partial delivery: FR-EC-3 (news-keyword event draft path; DGFT path in U3).
- Cross-cutting: FR-FCST-11 (prompt anti-confusion clause — U4's prompt sets the species tag that U6's prompt filters on).
- NFRs owned: NFR-OBS-1 (Langfuse + `llm_calls`).
- User stories delivered: US-2.1 (extraction produces structured facts), US-2.2 (Amomum-vs-Elettaria acceptance), US-2.3 (unknown grade review flag), US-2.4 (event_type classification), US-2.5 (JSON schema rejection), US-2.6 (cascade primary-source), US-2.7 (stale price suspected flag).

**Owns.**
- LangGraph nodes: `extract_facts_from_article`, `batch_extract_from_queue`.
- Prompt templates: `shared/nepricer_shared/prompts/extraction/v1.py` (initial), `v2.py`, ... (versioned).
- Pydantic v2 tool schemas: `PriceFactTool`, `EventFactTool`.
- JSON-schema validator wrapper + rejection logger.
- Anthropic SDK client factory with prompt-cache configuration.
- Amomum-vs-Elettaria guardrail regex and species-tag logic.
- Grade normalisation lookup: `worker/src/extraction/grade_normaliser.py` reading from `grade_taxonomy`.
- Primary-source resolver: `worker/src/extraction/primary_source_resolver.py`.
- News-keyword event drafter: `worker/src/extraction/event_drafter.py`.

**Consumes.**
- U1 outputs: Anthropic key from Secrets Manager, Fargate compute.
- U2 outputs: `articles` reader, `price_facts` writer, `event_facts` writer (view or table), `llm_calls` writer, `grade_taxonomy` reader, `sources_registry` reader (for tier weighting in confidence heuristic).
- U3 outputs: SQS messages on `nepricer-extract-main` with `article_id`; raw HTML/PDF via `articles.raw_snapshot_s3` (S3 GET).
- External: Anthropic API (Claude Haiku 4.5 via `claude-haiku-4-5` model ID); Langfuse OTLP endpoint (self-hosted sidecar in the API task).

**Language / stack.**
- Python 3.12.
- LangGraph 0.6.11.
- Anthropic Python SDK ≥ 0.60 (`anthropic`).
- Pydantic v2.
- Langfuse SDK 3.x.
- `httpx` 0.27.x (for OTLP export).
- `pypdf` 4.3.x (only for DGFT keyword scanning, if needed at MVP — most extraction is HTML).

**Directory structure (owned by U4).**
```
himalayan-arb/
  worker/
    src/
      extraction/
        __init__.py
        graph.py                        # LangGraph subgraph for extraction phase
        node.py                         # extract_facts_from_article() implementation
        anthropic_client.py             # SDK factory + cache config
        schemas.py                      # Pydantic v2: PriceFactTool, EventFactTool
        grade_normaliser.py             # source string -> grade_code lookup
        primary_source_resolver.py      # FR-EXT-5 cascade prevention
        event_drafter.py                # news keyword -> event_calendar draft
        species_guardrail.py            # Amomum-vs-Elettaria regex check
        json_validator.py               # tool-call output validation
        batch.py                        # batch dequeue + concurrent extract
    tests/
      unit/
        test_species_guardrail.py       # FR-EXT-2 acceptance (Kochi/Kerala fixture)
        test_grade_normaliser.py        # FR-EXT-6 - unknown grade emits 'unspecified'
        test_primary_source_resolver.py # FR-EXT-5 cascade detection
        test_stale_flag.py              # FR-EXT-4 date separation
        test_json_validator.py          # US-2.5 rejection on schema failure
      integration/
        test_extract_50_snippets.py     # hand-labeled Nepali test corpus (target >=85% Sprint 3, >=90% Sprint 8)
        test_amomum_elettaria.py        # end-to-end with fixture Kochi article
        test_cascade_5_articles.py      # 5 articles quoting one FLCEN statement -> primary_source_id count = 1
  shared/
    nepricer_shared/
      prompts/
        extraction/
          __init__.py
          v1.py                         # initial system prompt (blocks A-I per App Design 6.1)
          fixtures/
            few_shot_spices_board.md
            few_shot_kathmandu_post_quote.md
            few_shot_dgft_notification.md
          test_corpus/                  # 50 hand-labeled Nepali snippets + gold labels
            snippet_001.json
            ...
            snippet_050.json
```

**External libraries (pinned).**
```
anthropic>=0.60,<0.70
langgraph==0.6.11
langchain-anthropic>=0.3,<0.4
pydantic>=2.8,<3.0
langfuse>=3.0,<4.0
pypdf>=4.3,<5.0
```

**Interface contracts.**
- **Consumes U2:** `shared.nepricer_shared.db.fact_store.insert_price_facts_batch(...)`, `shared.nepricer_shared.db.event_calendar_store.insert_draft(...)`, `shared.nepricer_shared.db.llm_calls_store.insert(...)`, `shared.nepricer_shared.db.grade_taxonomy_store.by_source_string(...)`.
- **Consumes U3:** SQS message schema on `nepricer-extract-main`: `{article_id: uuid, corr_id: str, phase: 'extract'}`; `articles.raw_snapshot_s3` for the S3 GET.
- **Produces to U5:** newly written `price_facts` rows visible to U5's next reconciliation scan (no direct SQS message required; U5 scans on cron trigger).
- **Produces to U6:** same as above — U6 reads `price_facts` on its scheduled forecast run.
- **Produces to U9 (via DB):** `llm_calls` rows with `phase='extract'` drive the daily cost dashboard and FR-ALERT-7 threshold check.
- **Produces to U8 (via DB):** `unknown_grade_encountered=true` flag surfaces on the Admin dashboard for review (US-2.3).

**Failure isolation.**
- JSON schema validation failure → zero fact rows written; article marked with a diagnostic in `articles.extraction_error`; run continues to next article in the batch.
- Anthropic API 5xx → exponential backoff up to 3 retries; on persistent failure, message returns to SQS (visibility timeout expires); after 3 receives, DLQ.
- Anthropic 429 rate limit → `Retry-After` respected; on persistent 429 for > 10 min, halt the run and emit alert.
- Prompt-cache miss → still functional but ~5–10× more expensive per call; U9 cost alert catches persistent misses.
- Amomum-vs-Elettaria false-negative → any fact whose article contains Kerala/Kochi/AGEB keywords is post-hoc tagged with `species='ambiguous'` by a nightly audit job; caught by weekly extraction eval.
- Prompt template regression → forced-fail CI: any change to `prompts/extraction/vN.py` triggers the 50-snippet precision test as a required check.

**Test strategy.**
- **Unit tests:** target ≥ 90% coverage on `worker/src/extraction/` (excluding `anthropic_client.py` which is thin SDK wrapper).
- **Species guardrail test:** 10 fixture articles (5 Kochi small-cardamom, 5 Ilam large-cardamom); assert species tags are correct 10/10 (100% on the fixture set is required — this is the "must-never-fail" test).
- **Grade normaliser test:** every grade in `grade_taxonomy` maps correctly; unknown "Extra Bold" → `'unspecified'` + flag.
- **Cascade test:** 5 articles quoting one FLCEN statement → `count(DISTINCT primary_source_id) = 1`.
- **50-snippet Nepali precision test:** hand-labeled test corpus stored in `shared/nepricer_shared/prompts/extraction/test_corpus/`. Precision computed as `TP / (TP + FP)` over the 50 snippets. Target: ≥ 85% at Sprint 3, ≥ 90% at Sprint 8.
- **Cost per call:** p95 < $0.02 verified on the 50-snippet corpus with cache hits.
- **Backtest inclusion:** every one of the 12 historical backtest events (E1–E12 per Requirements §2.6) has ≥ 1 article that this unit's extraction must correctly convert into structured facts. For events with contested dates, the test asserts extraction produces the annotated fact-and-fact-only.

**Acceptance gate (concrete checklist).**
- [ ] 50-snippet Nepali extraction precision ≥ 85% (Sprint 3 exit); ≥ 90% (Sprint 8 stretch).
- [ ] Amomum-vs-Elettaria unit test: 10/10 correct species tagging on fixture set.
- [ ] Cascade unit test: 5-article FLCEN fixture yields `count(DISTINCT primary_source_id) = 1`.
- [ ] p95 extraction cost per call < $0.02.
- [ ] Langfuse dashboard shows 100% of extraction LLM calls with `model`, `input_tokens`, `output_tokens`, `cache_read_tokens`, `cost_usd` populated.
- [ ] JSON-schema rejection test: fixture Haiku response with missing `commodity` field → zero fact rows written, `articles.extraction_error` populated, run status = `partial`.
- [ ] `stale_price_suspected` flag: fixture article published 2026-07-04 with `as_of_date=2026-05-01` (64d gap) → flag set true.
- [ ] Unknown grade "Extra Bold" → `price_facts.grade='unspecified'`, `unknown_grade_encountered=true`, admin dashboard surfaces the flag.
- [ ] Bedrock failover: with `LLM_PROVIDER=bedrock`, extraction still produces valid `price_facts` from the same fixture article.
- [ ] Every LLM call has a matching `llm_calls` row AND a Langfuse trace (belt-and-braces persistence verified).

**Estimated LOC + time.** ~2,000 lines of extraction code + ~1,500 lines of tests + prompt content (~500 lines) + 50-snippet corpus (~500 lines JSON). 10–12 person-days (L).

**Risks specific to this unit.**
1. **50-snippet precision plateaus below 85%** (DR2 from workflow-plan) — mitigation: curate test corpus starting Sprint 2 (not Sprint 3); use adversarial second-pass at forecast time (FR-FCST-12) as a downstream safety net; if plateau is at 82–85%, MVP still ships with a Sprint 8 catch-up push.
2. **Nepali-language Devanagari edge cases** — grade names may appear in Devanagari script (बोल्ड for Bold). Mitigation: include ≥ 15 Nepali-script snippets in the test corpus; grade normaliser has a Devanagari-transliteration fallback lookup.
3. **Prompt-cache miss surge on cache-key rotation** — if the grade taxonomy or system prompt is edited, all cache entries invalidate, spiking cost for ~1 hour. Mitigation: schedule prompt edits during low-traffic windows; U9 cost alert catches sustained overruns.

---

### U5: Reconciliation Agent

**Purpose.** Nightly (and event-triggered) scan of the fact ledger for `(commodity, grade, market, as_of_date)` tuples with > 15% price divergence across sources (FR-REC-1). For each detected conflict, write a `conflicts` row, invoke **Claude Sonnet 4.6** to propose a resolution with rationale that cites specific `price_fact_id` values (FR-REC-2), and route anchor-grade conflicts within the 7-day forecast window to the human review queue (FR-REC-3, FR-HRG-4). Enforce the single-source cascade cap (FR-REC-4).

**Scope IN.**
- LangGraph node `detect_conflicts(scan_window_days=7) -> [conflict_id]` — SQL-based divergence detection over the last 7 days of `price_facts`.
- LangGraph node `propose_resolution(conflict_id) -> AiProposedResolution` — Sonnet 4.6 tool-call with a schema-constrained output (App Design §6.2 Block E).
- Sonnet 4.6 system prompt with 6 must-contain blocks: Role, material-difference thresholds per commodity (Cardamom > 10%, Ginger > 15%, Amriso > 20%), 5 legitimate-difference categories (formal-vs-informal, measurement-basis, different-market, stale-vs-fresh, grade-ambiguity), never-silently-pick-a-winner rule with fact-ID citation requirement, tool output schema, rescind-to-human escape hatch.
- Prompt template versioning in `shared/nepricer_shared/prompts/reconciliation/vN.py`.
- Cascade cap enforcement (FR-REC-4): during resolution, corroboration count uses `COUNT(DISTINCT primary_source_id)` — N articles quoting one primary source count as 1.
- Anchor-grade routing (FR-REC-3, FR-HRG-4): if `commodity_anchor_grade AND (as_of_date within 7 days of next scheduled forecast run)` → `resolution_status='pending_human'`; otherwise auto-commit after 1 hour.
- `conflicts` writer with all required fields: `disputing_fact_ids`, `price_range_min/max`, `divergence_pct`, `ai_proposed_resolution` JSONB, `resolution_status`.
- Rationale guardrail: if Sonnet's rationale is < 40 words OR lacks 2 fact-ID citations, retry once with a stronger constraint; if still generic, force `action='rescind_to_human'` with a diagnostic note.
- Cron scheduling: nightly at 22:00 UTC (after ingestion + extraction complete); event-triggered on major extraction batches (SQS message from U4 on threshold `> 20 new facts`).
- SNS notification to U9 on review-queue-depth threshold breach (`> 10 pending_human` for 48h).

**Scope OUT.**
- No extraction (U4).
- No forecast generation (U6).
- No cross-market comparisons (Birtamod vs Siliguri) as conflicts — these are legitimate spread; only same-market `(commodity, grade, market, as_of_date)` tuples trigger detection.
- No auto-resolution of anchor-grade conflicts (always routes to human review per FR-REC-3).
- No prompt A/B testing framework.

**Requirements traceability.**
- FRs owned: FR-REC-1..4 (all four reconciliation FRs), FR-HRG-4 (anchor-grade routing).
- NFRs owned: NFR-OBS-1 (Langfuse + `llm_calls` for reconciliation phase).
- User stories delivered: US-3.1 (conflict detection), US-3.2 (AI proposal within 1h), US-3.3 (fact-ID citation), US-3.4 (auto-commit non-anchor after 1h), US-7.5 (Conflicts Panel data source — U8 owns UX; U5 provides the data).

**Owns.**
- LangGraph nodes: `detect_conflicts`, `propose_resolution`.
- Prompt templates: `shared/nepricer_shared/prompts/reconciliation/v1.py`.
- Conflict detection SQL (`worker/src/reconciliation/detection.py`).
- Sonnet prompt construction + tool-call handler (`worker/src/reconciliation/sonnet_reconciler.py`).
- Anchor-grade routing logic (`worker/src/reconciliation/routing.py`).
- Postgres view `v_open_conflicts` for U8 review queue (DDL migrated as part of U2's schema, but the semantic contract is owned by U5).
- Cron rule `nepricer-reconciliation-nightly` (EventBridge Scheduler entry added to `infra/stacks/scheduler.py`).

**Consumes.**
- U1 outputs: Anthropic key from Secrets Manager, Fargate compute.
- U2 outputs: `price_facts` reader (scan window), `sources_registry` reader (tier weighting in AI proposal), `grade_taxonomy` reader (anchor flag), `conflicts` writer, `llm_calls` writer, `event_calendar` reader (next-forecast-run window).
- U4 outputs: fresh `price_facts` rows (indirect — U5 reads whatever is written).
- External: Anthropic API (Claude Sonnet 4.6 via `claude-sonnet-4-6` model ID).

**Language / stack.**
- Python 3.12.
- LangGraph 0.6.11.
- Anthropic Python SDK ≥ 0.60.
- Pydantic v2.
- Langfuse SDK 3.x.

**Directory structure (owned by U5).**
```
himalayan-arb/
  worker/
    src/
      reconciliation/
        __init__.py
        graph.py                        # LangGraph subgraph for reconciliation phase
        detection.py                    # SQL divergence detector
        sonnet_reconciler.py            # Sonnet 4.6 tool-call + rationale guardrail
        routing.py                      # anchor-grade -> pending_human logic
        cascade_cap.py                  # FR-REC-4 corroboration counting
    tests/
      unit/
        test_detection.py               # SQL against fixture facts (>15% divergence)
        test_routing.py                 # anchor + 7d window -> pending_human
        test_cascade_cap.py             # FR-REC-4 count(DISTINCT primary_source_id)
        test_rationale_guardrail.py     # short/generic rationale -> retry then rescind
      integration/
        test_end_to_end_conflict.py     # inject conflicting Bold cardamom -> conflict row -> Sonnet -> pending_human
  shared/
    nepricer_shared/
      prompts/
        reconciliation/
          __init__.py
          v1.py                         # system prompt (blocks A-F per App Design 6.2)
```

**External libraries (pinned).**
```
anthropic>=0.60,<0.70
langgraph==0.6.11
langchain-anthropic>=0.3,<0.4
pydantic>=2.8,<3.0
langfuse>=3.0,<4.0
```

**Interface contracts.**
- **Consumes U2:** `fact_store` reader with the scan-window SQL query pattern; `conflicts_store.insert(...)`, `conflicts_store.update_ai_proposed(...)`, `llm_calls_store.insert(phase='reconcile')`.
- **Consumes U4:** indirectly via `price_facts` (no direct SQS from U4 to U5; U5 scans on cron).
- **Produces to U6:** `conflicts.conflict_flag` on `price_facts` (via view) — U6's freshness/corroboration scores exclude facts referenced in an open (unresolved) conflict.
- **Produces to U8:** `v_open_conflicts` view populates the Conflicts Panel; `POST /conflicts/{id}/resolve` from U8 writes to `conflicts.resolution_status`.
- **Produces to U9:** SNS message on review-queue-depth threshold; `llm_calls` rows with `phase='reconcile'` drive cost dashboard.

**Failure isolation.**
- Sonnet API outage → Bedrock failover per NFR-AVAIL-3 (env-var toggle same as U4).
- AI proposal fails to populate within 1 hour (US-3.2 acceptance) → monitored by U9; alert fires if `ai_proposed_resolution IS NULL AND created_at < NOW() - INTERVAL '1 hour'` on any open conflict.
- Generic AI rationale (< 40 words or no fact IDs) → retry once with stronger constraint; if still generic, `action='rescind_to_human'` — no silent auto-commit of a bad resolution.
- Anchor-grade conflict spam (backtest scenario) → U9 alarms on review-queue-depth > 10 for 48h; operator can bulk-approve/reject via U8's Review Queue.
- Silent auto-commit of a bad non-anchor resolution → mitigated by human-gate on anchor-grade + 7-day window; auto-committed non-anchor resolutions are visible in the Admin audit log for post-hoc review.

**Test strategy.**
- **Unit tests:** target ≥ 85% coverage on `worker/src/reconciliation/`.
- **Detection SQL test:** fixture set with 3 Bold cardamom facts (Rs 2,350, Rs 2,150, Rs 2,180 same market same day) → assert conflict detected for the first vs second pair (9.3% divergence, below 10%); assert conflict detected for a 20% synthetic divergence.
- **Anchor-grade routing test:** anchor grade Bold + `as_of_date` = tomorrow → `pending_human`; anchor grade + `as_of_date` = 60 days out → auto-commit.
- **Cascade cap test:** 5 fact rows with the same `primary_source_id` → corroboration count = 1.
- **Rationale guardrail test:** fixture Sonnet response with generic text and no fact IDs → retry once; second generic response → `action='rescind_to_human'`.
- **Integration test:** inject 2 conflicting Bold cardamom Birtamod quotes with 20% divergence → conflict row appears → Sonnet writes `ai_proposed_resolution` with cited fact IDs → anchor + 7d window routes to `pending_human`.
- **Backtest inclusion:** at least 2 of the 12 backtest events (E5 2018 cardamom collapse, E9 2023 ginger shortfall) involve documented source conflicts — U5's reconciliation output at replay time is evaluated for whether it would have correctly flagged the conflict as material.

**Acceptance gate (concrete checklist).**
- [ ] Inject two conflicting Bold cardamom Birtamod quotes (Rs 2,350 vs Rs 2,850, 21% divergence) → `conflicts` row appears within 1 minute of the reconciliation scan.
- [ ] Sonnet AI-proposed resolution written to `conflicts.ai_proposed_resolution` within 1 hour of conflict detection.
- [ ] Rationale cites specific `price_fact_id` UUIDs (regex match on rationale text).
- [ ] Anchor-grade conflict (Bold) with `as_of_date` in the next 7 days → `resolution_status='pending_human'`; visible in `v_open_conflicts`.
- [ ] Non-anchor conflict (Chotadana) with `as_of_date` next 7 days → auto-commit after 1h; visible in Admin audit log.
- [ ] Cascade test: fixture set with 5 articles all citing FLCEN → `count(DISTINCT primary_source_id) = 1` in the conflict's corroboration metric.
- [ ] Sonnet cost per resolution call: p95 < $0.05 (well under FR-ALERT-7 daily $8 budget).
- [ ] Langfuse trace exists for every reconciliation call.
- [ ] Bedrock failover: with `LLM_PROVIDER=bedrock`, reconciliation still produces valid resolutions.

**Estimated LOC + time.** ~800 lines of reconciliation logic + ~600 lines of tests + prompt content (~300 lines). 5–7 person-days (M).

**Risks specific to this unit.**
1. **Sonnet rationale is generic and not fact-ID-cited** (Priya's frustration mode) — mitigation: hard guardrail rejects rationales < 40 words or without 2 fact-ID citations; retry once then rescind-to-human. No silent generic-rationale auto-commit.
2. **Anchor-grade conflict spam** in early backtest days — mitigation: review-queue-depth alarm at > 10 items for 48h; operator can bulk-approve or bulk-reject via U8 Review Queue; per-commodity divergence thresholds tuned in Sprint 5–6.
3. **Cross-market false-positives** — Birtamod Rs 2,350 vs Siliguri Rs 2,150 is legitimate 9.3% spread, not a conflict. Mitigation: detection SQL keys on `(commodity, grade, market, as_of_date)` — same-market only. Fixtures verify this.

---

### U6: Forecasting Agent

**Purpose.** The publish layer. Produce JSON-contract forecasts (FR-FCST-1) at 1w and 2w horizons for Cardamom Bold/Jumbo Jet/Ordinary and Ginger Fresh/Dried A, plus monthly seasonal outlooks for Amriso. Implement the 4-layer hybrid (rule engine + LLM reasoning + seasonal-naive baseline + reconciliation) with the 5-subscore weighted geometric-mean confidence formula, adversarial second-pass at confidence ≥ 0.6, mandatory ≥ 3 evidence-fact-IDs, grade anchor-and-spread derivation, freshness gate, defer-to-baseline gate, and routing of HIGH-confidence forecasts to the human review queue.

**Scope IN.**
- LangGraph subgraph `generate_forecast(commodity, grade, horizon, as_of_date) -> Forecast`.
- **Layer A — Rule Engine** (deterministic, versioned):
  - Initial ~25 rules from Research 04-§3.1 (harvest, festival, border, monsoon, disease, GST-whipsaw, Ramadan T-30, Indian production shortfall).
  - Rules stored in a YAML DSL under `shared/nepricer_shared/rules/v1.yaml` (Open Question #10 in App Design §15 tentatively resolved as YAML; may switch to Python decorators during Sprint 4 Functional Design).
  - Rule versioning via `effective_at` / `superseded_at` metadata; the rule set as a whole is git-sha-versioned.
  - Rule evaluator: `rule_engine.evaluate(facts, calendar_events, commodity) -> [RuleMatch]`.
- **Layer B — Sonnet 4.6 Reasoning Node:**
  - System prompt with 8 must-contain blocks (App Design §6.3 A–H) including verbatim anti-confusion clause, 7 internalised structural rules from Research 04-§3.1.
  - Evidence-array requirement (≥ 3 fact IDs, all with `observed_at ≤ generated_at`).
  - Abstention rule: if < 3 supporting evidence facts, emit `direction=FLAT, magnitude=SLIGHT, confidence=0.0, reasoning='insufficient signal'`.
  - Output schema: `{commodity, grade, horizon, direction, magnitude_band, confidence, evidence_fact_ids, structural_rules_fired, conflict_flag, reasoning}`.
  - Prompt cache markers on system prompt + tool schema + grade taxonomy digest (~6k tokens).
- **Layer C — Seasonal-Naive Baseline:**
  - Directional baseline: last-year same-week direction (or last-3-year median direction if last year is anomalous).
  - No LLM call — pure Python arithmetic against `price_facts`.
- **Layer D — Reconciliation + Defer-to-Baseline Gate:**
  - If Layer A + Layer B agree → publish forecast.
  - If they disagree → `conflict_flag=true`, confidence penalised, routed to human review regardless of confidence badge (FR-HRG-2).
  - If Layer A + B combined 90-day rolling hit-rate does NOT beat Layer C baseline → emit FLAT with `suppressed_reason='system_defers_to_baseline'` (FR-FCST-6).
- **Confidence Formula (FR-FCST-7)** — weighted geometric mean of 5 subscores:
  - `freshness_score` (weight 0.30) — based on days-since-last-Tier-1 fact for the commodity.
  - `corroboration_score` (0.25) — number of independent primary sources (cascade-capped).
  - `conflict_penalty_score` (0.15) — 1.0 if no open conflicts touch the evidence; reduced otherwise.
  - `analogue_backtest_score` (0.15) — trailing 90-day rolling hit-rate for this `(commodity, grade, horizon)`.
  - `layer_agreement_score` (0.15) — 1.0 if Layer A + Layer B agree; reduced otherwise.
  - Exact mathematical shape of each subscore deferred to Sprint 4 Functional Design (Open Question #4 in App Design §15).
- **Adversarial Second-Pass (FR-FCST-12):**
  - Triggered on confidence ≥ 0.6.
  - Separate Sonnet call with the SAME facts and prompt appended with "Argue the OPPOSITE direction".
  - Counter-argument stored in `forecasts.adversarial_pass` JSONB.
  - If counter-argument judged "materially compelling" (Sonnet self-judge — Open Question #7), confidence -= 0.15.
- **Grade Anchor-and-Spread Derivation (FR-FCST-10):**
  - Cardamom Jumbo Jet = 0.93 × Bold ± 3%, Ordinary = 0.87 × Bold ± 4%.
  - Ginger anchor Dried A; Fresh derived similarly (spread ratio TBD in Functional Design).
  - Derived rows tagged `derivation='anchor_and_spread'`.
- **Freshness Gate (FR-FCST-9):**
  - Cardamom Tier-1 stale after 7 days; Ginger after 5; Amriso after 30.
  - On stale → forecast emits FLAT with `suppressed_reason='tier1_stale'`; no LLM call made (cost saving).
- **Token Budget Kill-Switch (NFR-COST-3):**
  - Per-forecast budget: 40,000 tokens across all LLM calls for the run.
  - On exceed → abort mid-forecast; FLAT tombstone with `suppressed_reason='token_budget_exceeded'`.
- **Review-Queue Routing (FR-HRG-1, FR-HRG-2):**
  - `confidence >= 0.75` → `review_status='pending_review'` (HIGH badge, review-gated).
  - `conflict_flag=true` → always review, regardless of confidence.
  - `confidence < 0.40` → `review_status='auto_published'` with `suppressed_reason` set (DEFERRED badge, emits FLAT).
  - Otherwise → `review_status='auto_published'`.
- **Publishing Thresholds (FR-FCST-8):**
  - ≥ 0.75 = HIGH (alert-eligible, review-gated).
  - 0.55–0.75 = MEDIUM (auto-published).
  - 0.40–0.55 = LOW (auto-published).
  - < 0.40 = DEFERRED (FLAT tombstone).
- Cron scheduling: daily at 08:00 UTC for cardamom Bold + ginger Dried A; horizons 1w + 2w. Amriso seasonal outlook runs monthly on the 1st.

**Scope OUT.**
- No extraction (U4).
- No reconciliation SQL (U5 — but U6 reads `conflicts` to compute `conflict_penalty_score`).
- No 3-month directional forecasts (FR-FCST-2 — post-MVP).
- No daily point-price forecasts (FR-FCST-2 — post-MVP).
- No Ordinary-grade published forecast tile at MVP (workflow-plan §7 deferral); Ordinary is computed as anchor-and-spread but the dashboard tile is deferred.
- No Cardamom Jumbo Jet or Ordinary as separate LLM calls — they are derived via spread from Bold.
- No amriso 1w/2w forecasts (FR-FCST-3 — seasonal outlook only).

**Requirements traceability.**
- FRs owned: FR-FCST-1..12 (all twelve forecasting FRs), FR-HRG-1 (HIGH review-gate), FR-HRG-2 (conflict-flag review-gate).
- NFRs owned: NFR-COST-3 (token budget), NFR-PERF-1 (24h time-to-signal), NFR-OBS-2 (audit trail — Layer A/B/C/D outputs, adversarial pass, reasoning all stored).
- User stories delivered: US-4.1 (evidence-cited forecasts), US-4.2 (Layer A rules), US-4.3 (Layer B LLM), US-4.4 (Layer C baseline), US-4.5 (5-subscore confidence — Priya's trust anchor), US-4.6 (freshness gate), US-4.7 (adversarial pass), US-4.8 (defer-to-baseline).

**Owns.**
- LangGraph subgraph `generate_forecast`.
- Rule engine + rule set YAML DSL under `shared/nepricer_shared/rules/`.
- Layer A rule evaluator (`worker/src/forecasting/rule_engine.py`).
- Layer B Sonnet reasoner (`worker/src/forecasting/sonnet_reasoner.py`).
- Layer C baseline computer (`worker/src/forecasting/baseline.py`).
- Layer D reconciler + defer-to-baseline gate (`worker/src/forecasting/layer_d.py`).
- Confidence formula (`worker/src/forecasting/confidence.py`).
- Adversarial pass (`worker/src/forecasting/adversarial.py`).
- Anchor-and-spread deriver (`worker/src/forecasting/anchor_spread.py`).
- Freshness gate + staleness thresholds (`worker/src/forecasting/staleness.py`).
- Token budget accountant (`worker/src/forecasting/token_budget.py`).
- Review-queue router (`worker/src/forecasting/review_router.py`).
- Prompt templates: `shared/nepricer_shared/prompts/forecasting/v1.py` + adversarial variant.
- Cron rule `nepricer-forecast-daily` + `nepricer-forecast-monthly-amriso` in `infra/stacks/scheduler.py`.

**Consumes.**
- U1 outputs: Anthropic key, Fargate compute.
- U2 outputs: `price_facts` reader (with freshness filter), `event_calendar_store.active_in(...)`, `grade_taxonomy` reader (anchor + spread), `sources_registry.source_tier` (confidence weighting), `forecasts_store.write(...)` (invoking pre-insert trigger), `llm_calls_store.insert(...)`, `backtest_runs` reader (trailing 90-day rolling hit-rate for defer-to-baseline).
- U4 outputs: fresh `price_facts` (indirect — U6 reads whatever U4 has written).
- U5 outputs: `conflicts.resolution_status` (for `conflict_penalty_score` subscore).
- External: Anthropic API (Claude Sonnet 4.6 for Layer B + adversarial).

**Language / stack.**
- Python 3.12.
- LangGraph 0.6.11.
- Anthropic Python SDK ≥ 0.60.
- Pydantic v2.
- `pyyaml` ≥ 6.0 (for YAML DSL rule loading).
- Langfuse SDK 3.x.

**Directory structure (owned by U6).**
```
himalayan-arb/
  worker/
    src/
      forecasting/
        __init__.py
        graph.py                        # LangGraph subgraph: generate_forecast
        rule_engine.py                  # Layer A evaluator
        sonnet_reasoner.py              # Layer B LLM call
        baseline.py                     # Layer C seasonal-naive
        layer_d.py                      # reconciliation + defer-to-baseline
        confidence.py                   # 5-subscore geometric mean
        adversarial.py                  # FR-FCST-12 second-pass
        anchor_spread.py                # FR-FCST-10 grade derivation
        staleness.py                    # freshness gate
        token_budget.py                 # NFR-COST-3 accountant
        review_router.py                # FR-HRG-1/2 routing
    tests/
      unit/
        test_rule_engine.py             # 25 rules against fixtures
        test_confidence_formula.py      # geometric mean, subscore weights
        test_freshness_gate.py          # stale Tier-1 -> FLAT
        test_defer_to_baseline.py       # 90-day rolling
        test_adversarial.py             # counter-argument stored, confidence -= 0.15
        test_anchor_spread.py           # Jumbo Jet = 0.93 * Bold +/- 3%
        test_token_budget.py            # abort on overrun
        test_review_router.py           # HIGH / conflict_flag routing
      integration/
        test_end_to_end_cardamom_bold.py  # live-facts-in -> forecast row with >=3 evidence IDs
        test_ginger_dried_a.py
        test_amriso_seasonal.py
  shared/
    nepricer_shared/
      rules/
        __init__.py
        v1.yaml                         # ~25 initial structural rules
        loader.py                       # YAML DSL -> Rule objects
        types.py                        # Rule, RuleMatch dataclasses
      prompts/
        forecasting/
          __init__.py
          v1.py                         # Layer B system prompt (blocks A-H per App Design 6.3)
          adversarial_v1.py             # variant appended for FR-FCST-12
```

**External libraries (pinned).**
```
anthropic>=0.60,<0.70
langgraph==0.6.11
langchain-anthropic>=0.3,<0.4
pydantic>=2.8,<3.0
pyyaml>=6.0,<7.0
langfuse>=3.0,<4.0
scipy>=1.13,<1.14                       # for baseline seasonal-naive median
```

**Interface contracts.**
- **Consumes U2:** `fact_store.query_pit(as_of, commodity, grade, freshness_days)`, `event_calendar_store.active_in(...)`, `grade_taxonomy` reader, `sources_registry` reader, `forecasts_store.write(forecast)` with pre-insert trigger, `llm_calls_store.insert(phase='reason'|'adversarial')`, `backtest_runs` reader for trailing hit-rate.
- **Consumes U4:** fresh `price_facts` (indirect — read via U2's fact_store).
- **Consumes U5:** `conflicts.resolution_status` for the `conflict_penalty_score` subscore.
- **Produces to U7 (Backtest):** `generate_forecast(as_of, forced_pit=true)` — U7 calls this exact function with a point-in-time enforced flag.
- **Produces to U8:** `forecasts` rows with all fields populated; `GET /forecasts` and `GET /forecasts/{id}` in U8's API read these.
- **Produces to U9:** SNS message on HIGH-badge auto-published transition (or CDC via `pg_logical` — Open Question #13); `llm_calls` rows with `phase='reason'|'adversarial'` drive cost dashboard.

**Failure isolation.**
- Fewer than 3 evidence facts available → forecast auto-rejected at DB level by U2's trigger; tombstone row written with `direction=FLAT, suppressed_reason='insufficient_evidence'`.
- Tier-1 staleness → FLAT tombstone with `suppressed_reason='tier1_stale'`; no LLM call made (cost saving).
- Token budget exceeded → run aborts mid-forecast; FLAT tombstone with `suppressed_reason='token_budget_exceeded'`.
- Layer A + B disagreement → `conflict_flag=true`, confidence penalised, routed to human review regardless of confidence — no silent publish on disagreement.
- Adversarial pass finds materially compelling counter-argument → confidence downgraded by 0.15; may drop below HIGH threshold and skip review queue.
- Anthropic outage → Bedrock failover per NFR-AVAIL-3.
- Defer-to-baseline check fails (A + B don't beat C on 90-day rolling) → FLAT with `suppressed_reason='system_defers_to_baseline'`.

**Test strategy.**
- **Unit tests:** target ≥ 90% coverage on `worker/src/forecasting/` — this unit has the highest correctness stakes, coverage bar is set higher.
- **Rule engine test:** each of the 25 initial rules has a fixture set (facts + calendar + expected `RuleMatch`); assert 25/25 fire correctly.
- **Confidence formula test:** synthetic subscore inputs → geometric mean → assert weight application. Include the Priya-frustration case (single subscore = 0.1, others = 0.9 → confidence collapses per geometric-mean behavior).
- **Freshness gate test:** mocked stale Tier-1 (7d for cardamom, 5d for ginger, 30d for amriso) → forecast emits FLAT with `suppressed_reason='tier1_stale'`; no LLM call made.
- **Defer-to-baseline test:** mocked backtest_runs table with A+B hit-rate < C baseline → forecast emits FLAT with `suppressed_reason='system_defers_to_baseline'`.
- **Adversarial pass test:** at confidence 0.65, adversarial is invoked; counter-argument stored; if judged compelling, confidence = 0.50.
- **Anchor-spread test:** Bold prediction UP MODERATE with confidence 0.72 → Jumbo Jet forecast derived with confidence penalty ≈ 0.03 (spread sigma).
- **Token budget test:** synthetic scenario with cumulative token count exceeding 40k → run aborts, tombstone written.
- **Integration test:** first live cardamom Bold 1w + 2w forecasts produced from real Sprint-3-collected facts; assert `evidence_fact_ids` count ≥ 3 and all IDs resolve.
- **Backtest inclusion:** ALL 12 backtest events (E1–E12 per Requirements §2.6) are replayed against U6's `generate_forecast(as_of=event_date - 1 day, forced_pit=true)`. Success criteria evaluated in U7.

**Acceptance gate (concrete checklist).**
- [ ] First live cardamom Bold 1w and 2w forecasts appear in `forecasts` table with `evidence_fact_ids` count ≥ 3 (FR-FCST-4 DB trigger enforces this).
- [ ] Adversarial-pass counter-argument stored in `forecasts.adversarial_pass` JSONB for every forecast with `confidence >= 0.6`.
- [ ] Freshness gate unit test: mocked stale Tier-1 → forecast emits FLAT, `suppressed_reason='tier1_stale'`, and NO LLM call is made (Langfuse trace count for the run = 0).
- [ ] Defer-to-baseline unit test: mocked 90-day rolling with A+B < C → forecast emits FLAT, `suppressed_reason='system_defers_to_baseline'`.
- [ ] Cost per forecast run: p95 < $0.15 (well under FR-ALERT-7 daily $8 budget).
- [ ] Cardamom Bold + Jumbo Jet + Ordinary forecasts all written for one run; Jumbo Jet has `derivation='anchor_and_spread'`; Ordinary similarly.
- [ ] Confidence formula unit test: 5 synthetic subscore combinations → assert geometric mean with published weights matches expected values within 0.01 tolerance.
- [ ] Token budget test: cumulative 45k → run aborts, tombstone `suppressed_reason='token_budget_exceeded'`.
- [ ] HIGH-badge routing: forecast with confidence 0.80 → `review_status='pending_review'`.
- [ ] `conflict_flag=true` routing: even with confidence 0.50 → `review_status='pending_review'` (FR-HRG-2).

**Estimated LOC + time.** ~2,500 lines of forecasting code + ~2,000 lines of tests + ~1,000 lines of YAML DSL rules + prompt content. 10–14 person-days (L).

**Risks specific to this unit.**
1. **Layer B disagrees with Layer A rules more than expected** → high `conflict_flag=true` rate → most forecasts route to human review → operator swamped. Mitigation: measure disagreement rate on trailing 30 days mid-Sprint 4; adjust rule priors if disagreement > 40%.
2. **Rule-version pinning subtleties** (FR-BT-3 requires it for backtest in Sprint 5) — mitigation: get the `effective_at`/`superseded_at` schema right in Sprint 4, not retrofitted in Sprint 5. YAML DSL includes an `effective_from` field per rule.
3. **Adversarial pass "materially compelling" threshold is subjective** — mitigation: Open Question #7 defers exact judge criterion to Sprint 4 Functional Design; initial implementation uses a Sonnet self-judge with a keyword-based scoring fallback if self-judge is inconsistent.

---

### U7: Backtest Harness

**Purpose.** Point-in-time replay engine that reruns U6's forecasting agent against the 12 historical shock events (Requirements §2.6, E1–E12) with strict `observed_at < D AND ingested_at < D` filtering (FR-BT-2), an automated leakage-diff test, per-event scoring (directional_hit, lead_time_days, magnitude_in_band, false_positive_count, Brier score, McNemar p-value; FR-BT-4), aggregate hit-rate reporting, per-event Markdown+JSON reports persisted to S3 and `backtest_runs`, and a GitHub Actions CI job that fails on > 5pp regression vs baseline (FR-BT-5). **This is the acceptance gate for the entire system's trustworthiness.**

**Scope IN.**
- CLI: `python -m nepricer.backtest run --event E1..E12 --model-version <hash> --output=json`.
- CLI: `python -m nepricer.backtest leakage-diff` — the automated point-in-time integrity test.
- CLI: `python -m nepricer.backtest replay --event E1 --verbose` — single-event replay with full trace output for debugging.
- Historical shock scenario data curated in `tests/backtest/fixtures/historical-shocks.yaml` for all 12 events (E1–E12 per Requirements §2.6):
  - `event_id, event_date, commodity, grade, actual (direction_1w, magnitude_1w, direction_2w, magnitude_2w, price_before, price_after, lead_time_days_actual_move), sources_annotated, is_held_out, notes`.
  - E5 (2018 cardamom collapse) and E7 (2022 cardamom trough) flagged `is_held_out: true` — NOT used for rule tuning during MVP (Requirements §11 R8 mitigation).
- Point-in-time replay engine that calls `U6.generate_forecast(as_of=event_date - 1 day, commodity, grade, horizon, forced_pit=true)`.
- Metrics scorer producing all 6 metrics per event, per horizon (1w and 2w):
  - `directional_hit` (bool), `magnitude_in_band` (bool), `lead_time_days` (signed int), `false_positive_count` (int over trailing 90d non-event weeks), `brier_score` (float), `mcnemar_p_value` (float vs seasonal-naive baseline).
- Aggregate metrics at the run level: overall directional hit-rate (24 predictions), held-out subset hit-rate (E5, E7), commodity-split hit-rate, aggregate Brier, aggregate McNemar p-value.
- Report generator writing per-event Markdown + JSON reports to S3 `nepricer-backtest-reports-<account>-us-east-1/{run_id}/{event_id}.{md,json}` plus aggregate `{run_id}/summary.md`.
- `backtest_runs` writer — one row per event per run.
- Leakage-diff automated test: rerun event E9 (or any nominated leakage-sensitive event) with and without the time-gate; assert outputs materially differ (FR-BT-2 acceptance).
- Rule version pinning: filter rules by `effective_at < event_date AND (superseded_at IS NULL OR superseded_at > event_date)` (FR-BT-3).
- LLM output cache keyed on `(event_id, prompt_template_version, rule_set_hash, model)`; cache stored in S3 `nepricer-backtest-cache/`; cache-hit skips the LLM call.
- GitHub Actions CI job `.github/workflows/backtest.yml`:
  - Triggered on `pull_request` touching `worker/src/forecasting/**` or `shared/nepricer_shared/prompts/**` or `shared/nepricer_shared/rules/**` or `tests/backtest/fixtures/**`.
  - Brings up Postgres 16 container + runs migrations + loads seed + loads `historical-shocks.yaml`.
  - Runs full 12-event backtest with cache.
  - Runs leakage-diff test.
  - Compares aggregate hit-rate to `.backtest-baseline.json`; fails on regression > 5pp (FR-BT-5).
  - Posts report as PR comment; on `main` merge, commits updated baseline.
- FastAPI endpoints (read-only side; write side is admin-only) — exposed via U8 API tier:
  - `GET /backtest/latest` — most recent aggregate run summary.
  - `GET /backtest/runs/{backtest_run_id}` — specific run detail with report_s3 signed URL.
  - `POST /backtest/run` — manual trigger (admin-only); returns `202 Accepted` with poll-able `run_id`.

**Scope OUT.**
- No forecast logic (U6 owns; U7 calls U6's function).
- No LLM prompt authoring (U4/U5/U6 own their respective prompts).
- No dashboard UX (U8 owns the Backtest Results view; U7 provides the data).
- No fact-store queries outside the PIT wrapper (`fact_store.query_pit`) — direct SELECT is forbidden inside U7's code paths (enforced by lint rule + runtime assertion).

**Requirements traceability.**
- FRs owned: FR-BT-1..6 (all six backtest FRs), FR-FS-4 (point-in-time query pattern verified by leakage-diff test).
- User stories delivered: US-6.1 (backtest harness exists), US-6.2 (12-event replay), US-6.3 (per-event report + aggregate metrics + CI gate).
- Cross-cutting acceptance: workflow-plan Sprint 5 hard gate G-U7 — **aggregate directional hit-rate ≥ 55% is the entire system's trust gate.**

**Owns.**
- Backtest CLI (`worker/src/backtest/cli.py` — Typer-based).
- Historical shock fixture set (`tests/backtest/fixtures/historical-shocks.yaml`).
- PIT replay engine (`worker/src/backtest/replay.py`).
- Metrics scorer (`worker/src/backtest/scorer.py`) — Brier, McNemar via `scipy.stats`.
- Report generator (`worker/src/backtest/reporter.py`) — Markdown + JSON.
- LLM output cache (`worker/src/backtest/cache.py`).
- Leakage-diff test (`worker/src/backtest/leakage_diff.py`).
- `.github/workflows/backtest.yml` GitHub Actions workflow.
- `.backtest-baseline.json` at repo root.
- FastAPI router `backend/src/api/routers/backtest.py` (thin wrapper exposing the CLI functionality; the router itself lives in U8's directory tree, but the business logic and route contracts are U7's responsibility — co-owned interface documented explicitly).

**Consumes.**
- U2 outputs: `fact_store.query_pit(as_of, ...)`, `event_calendar_store.active_in(..., as_of_ts=D)`, `sources_registry` reader, `grade_taxonomy` reader, `backtest_runs_store.insert(...)`, `llm_calls_store` (for cost accounting during backtest).
- U6 outputs: `generate_forecast(as_of, commodity, grade, horizon, forced_pit=true)` — the function under test.
- External: Anthropic API (LLM calls during backtest); S3 (`nepricer-backtest-reports`, `nepricer-backtest-cache`).

**Language / stack.**
- Python 3.12.
- `scipy` 1.13.x (McNemar test, Brier score).
- `pyyaml` ≥ 6.0 (fixture loading).
- `typer` ≥ 0.12 (CLI framework).
- `jinja2` ≥ 3.1 (Markdown report templating).
- `pytest` ≥ 8.3 (leakage-diff runs as a pytest job in CI).

**Directory structure (owned by U7).**
```
himalayan-arb/
  worker/
    src/
      backtest/
        __init__.py
        cli.py                          # Typer CLI
        replay.py                       # PIT replay engine
        scorer.py                       # Brier, McNemar, directional_hit, magnitude_in_band
        reporter.py                     # Markdown + JSON report generator
        cache.py                        # LLM output cache keyed on (event, prompt, rules, model)
        leakage_diff.py                 # automated PIT integrity test
    tests/
      unit/
        test_scorer.py                  # metrics computation on synthetic inputs
        test_cache_key.py               # cache invalidation on prompt/rule hash change
        test_leakage_diff.py            # with/without time-gate materially differs
      integration/
        test_full_12_event_backtest.py  # end-to-end run against fixture set
  tests/
    backtest/
      fixtures/
        historical-shocks.yaml          # E1..E12 curated fixture
        e1_2016_ginger_bar.yaml         # per-event details if extracted
        ...
      integration/
        test_pr_regression_gate.py      # simulates the CI gate
  .github/
    workflows/
      backtest.yml                      # CI job (owned by U7, contributes to shared workflow set)
  .backtest-baseline.json               # aggregate hit-rate baseline (updated on main merge)
```

**External libraries (pinned).**
```
scipy>=1.13,<1.14
pyyaml>=6.0,<7.0
typer>=0.12,<0.13
jinja2>=3.1,<3.2
pytest>=8.3,<9.0
```

**Interface contracts.**
- **Consumes U6:** `generate_forecast(as_of, commodity, grade, horizon, forced_pit=true) -> Forecast` — must accept `forced_pit=true` to route all fact queries through `fact_store.query_pit()` and NEVER hit unrestricted `SELECT`. This is a hard contract U6 must honor.
- **Consumes U2:** `fact_store.query_pit(as_of, ...)`, `event_calendar_store.active_in(..., as_of_ts=D)` for rule version pinning.
- **Produces to U8 (via API):** `GET /backtest/latest`, `GET /backtest/runs/{id}`, `POST /backtest/run` — endpoints implemented by U8 but the response schemas and business logic are U7's responsibility.
- **Produces to CI (via `.backtest-baseline.json`):** aggregate hit-rate value read on every PR run.
- **Produces to S3:** per-event and aggregate reports at `nepricer-backtest-reports-<account>-us-east-1/{run_id}/`.

**Failure isolation.**
- Aggregate hit-rate below 55% → CI job fails; forecast layer is not trustworthy; must be tuned before Sprints 6/7 open. Deploy is blocked. This is the "expected friction" of the trust gate.
- Leakage-diff test fails → CI job fails hard; deploy blocked; must be fixed before any release.
- Historical fact data insufficient for an event → event scored as `insufficient_data`, not counted toward aggregate; documented uncertainty in report.
- CI cost overrun on backtest re-runs → cache-key on `(event, prompt, rules, model)` prevents re-runs of identical inputs; if cache invalidation is rare, cost is minimal.
- Rule versioning drift → filter fails at `effective_at` check; unit tested with a rule-version query fixture.
- S3 report bucket unwritable → CI fails; report can be recovered by re-running.

**Test strategy.**
- **Unit tests:** target ≥ 85% coverage on `worker/src/backtest/`.
- **Scorer test:** synthetic prediction/actual pairs → assert `directional_hit`, `Brier`, `McNemar` all match hand-computed values.
- **Cache-key test:** identical `(event_id, prompt_hash, rule_hash, model)` → cache hit; change prompt hash → cache miss.
- **Leakage-diff test:** run event E9 (2023 India ginger shortfall) with and without time-gate. Outputs must materially differ (e.g., forecast direction changes because forward-looking facts were in view). If outputs identical, test FAILS.
- **Full 12-event integration test:** load fixture, replay all 12 events, assert `backtest_runs` has 24 rows (12 events × 2 horizons), assert aggregate hit-rate is computed correctly.
- **Regression gate test:** simulate a PR that lowers aggregate hit-rate by 6pp → assert CI job fails.
- **Held-out subset test:** E5 and E7 not counted toward tuning aggregate; separate hit-rate reported.
- **Backtest inclusion:** this unit IS the backtest. Every historical event runs through here.

**Acceptance gate (concrete checklist).**
- [ ] **HARD GATE:** Aggregate directional hit-rate ≥ 55% on the 12-event backtest (24 predictions across 1w + 2w). If below 55%, forecast layer is not trustworthy; Sprint 6+ blocked.
- [ ] **HARD GATE:** Leakage-diff test passes — E9 with vs without time-gate produces materially different outputs.
- [ ] ≥ 6 of the 12 events called correctly on direction at 1w or 2w horizon.
- [ ] Every `backtest_run` has a full evidence chain (fact IDs) that resolves via `fact_store.query_pit(as_of=event_date - 1 day)`.
- [ ] All 6 metrics per event are computed and stored in `backtest_runs`.
- [ ] Per-event Markdown and JSON reports exist in S3 under `{run_id}/{event_id}.{md,json}`.
- [ ] Aggregate report `{run_id}/summary.md` includes overall + held-out hit-rate.
- [ ] CI regression job `backtest.yml` runs on a synthetic PR that reduces hit-rate by 6pp and fails with `regression > 5pp`.
- [ ] Held-out E5 and E7 hit-rate is reported separately from the tuning-set aggregate.
- [ ] Manual `POST /backtest/run` triggers a full re-run and returns `202 Accepted` with a poll-able `run_id`.
- [ ] Cache-hit rate on second consecutive backtest run ≥ 95% (proves cost management is effective).

**Estimated LOC + time.** ~1,500 lines of backtest code + ~1,200 lines of tests + fixture curation (~600 lines YAML across 12 events with source citations) + ~200 lines GitHub Actions workflow. 8–12 person-days (L). **Sprint 5 is dedicated primarily to this unit** because it is the trust gate.

**Risks specific to this unit.**
1. **Aggregate hit-rate below 55%** — highest risk of the whole workflow-plan (DR from workflow-plan §8). Mitigation: budget 3 person-days at end of Sprint 5 for rule tuning; if still below 55%, extend into Sprint 6 (delays cascade); document held-out vs tuning-set numbers so we know if we're overfitting.
2. **Historical price data sparse or contested** — 2016 ginger crash exact onset date is contested per Kathmandu Post archives. Mitigation: fixture `notes` field documents uncertainty; contested events flagged `is_held_out=true` conservatively.
3. **CI cost overrun on backtest** — Sprint 5 iterates rules/prompts and each iteration re-runs Sonnet on 12 events. Mitigation: LLM output cache on `(event, prompt, rules, model)` hash; expected cache hit ≥ 95% after first run; total Sprint-5 backtest LLM cost target < $10.

---

### U8: Dashboard & API

**Purpose.** Deliver the trader/analyst/admin UX via 9 must-have views (FR-DASH-2..9) plus admin surfaces (FR-ADMIN-1..5); expose typed JSON REST endpoints from FastAPI; enforce authenticated access via Cloudflare Access (MVP) or Cognito Hosted UI (production); implement the Review Queue single-action approve/reject/edit UX (FR-HRG-5); render forecast cards, evidence-chain expanders, staleness banners, conflicts panels, grade views, backtest results, event calendar editor, source registry admin, LLM cost dashboard, and human review actions log.

**Scope IN.**
- **FastAPI backend** (Python 3.12, FastAPI 0.114.x, Pydantic v2) serving REST endpoints per App Design §10:
  - `GET /forecasts`, `GET /forecasts/{id}`, `POST /forecasts/{id}/review`.
  - `GET /facts`, `GET /facts/{id}`.
  - `GET /conflicts`, `GET /conflicts/{id}`, `POST /conflicts/{id}/resolve`.
  - `GET /events`, `GET /events/{id}`, `POST /events`, `PUT /events/{id}`, `POST /events/{id}/approve`, `POST /events/{id}/retract`.
  - `GET /backtest/latest`, `GET /backtest/runs/{id}`, `POST /backtest/run` (routes owned by U8, business logic delegated to U7).
  - `GET /sources`, `GET /sources/{id}`, `PATCH /sources/{id}`, `POST /sources`.
  - `GET /ingestion-runs`.
  - `GET /ops/costs`, `GET /ops/top-forecasts-by-cost`, `POST /ops/kill-switch`.
  - `GET /review-queue` — union of pending forecasts + pending conflicts + draft events, powers US-7.3.
  - `GET /health` (no-auth), `GET /ready` (checks DB + S3 head + Anthropic reachability).
- **Cloudflare Access JWT middleware** — validates JWT signature + issuer + audience on every non-`/health` request; rejects with HTTP 401.
- **Next.js 15 frontend** (app router, React 19, Node 20) with pages:
  - `/` — home / summary tiles.
  - `/forecasts/[commodity]/[grade]` — Forecast Timeline (FR-DASH-2).
  - `/facts` — Source Drill-Down browser (FR-DASH-3).
  - `/conflicts` — Conflicts Panel (FR-DASH-4).
  - `/events` — Event Calendar view.
  - `/events/editor` — Event Calendar Editor (FR-DASH-8, US-7.7).
  - `/backtest` — Backtest Results (FR-DASH-7, US-6.3).
  - `/review-queue` — Review Queue with single-action approve/reject/edit (FR-DASH-9, FR-HRG-5, US-7.3).
  - `/admin/sources` — Source Registry admin (FR-ADMIN-1, US-10.1).
  - `/admin/costs` — LLM cost dashboard (FR-ADMIN-5, US-9.2).
  - `/admin/audit-log` — Human Review Actions log (FR-ADMIN-3).
- **Reusable React components:**
  - `ForecastCard` — direction + magnitude_band + confidence + evidence chain expander.
  - `EvidenceChain` — clickable fact-ID list resolving to `/facts/{id}` and then S3 signed URL.
  - `StalenessBanner` — red highlight if days-since-Tier-1 > threshold (US-7.4, FR-DASH-5).
  - `ConfidenceBadge` — HIGH/MEDIUM/LOW/DEFERRED visual states.
  - `ReviewQueueRow` — single-action approve/reject/edit-and-approve.
  - `ConflictSideBySide` — two disputing facts + AI proposal + rationale.
  - `GradeSpreadIndicator` — flags Jumbo Jet outside 0.93 ± 0.03 (US-7.6, FR-FCST-10).
  - `EventCalendarDiff` — before/after diff for event edits (US-7.7).
- **Chart rendering:** Recharts 2.13.x for Forecast Timeline (client-side).
- **Auth strategy at MVP:** Cloudflare Tunnel + Cloudflare Access. Cloudflare fronts the ALB; Access enforces email/domain-based auth via a Zero Trust policy; issues a signed JWT in a cookie/header; FastAPI middleware verifies the JWT signature using a public key stored in Secrets Manager.
- **Audit log writes:** every review action (approve, reject, edit, disable, enable, rotate, create) writes a `human_review_actions` row.
- **State transitions written by U8:**
  - `forecasts.review_status`: `pending_review → human_approved` (on approve) or `pending_review → rejected` (on reject).
  - `conflicts.resolution_status`: `pending_human → committed` (on approve) or `pending_human → rejected` (on reject).
  - `event_calendar`: new row with `supersedes=<old_id>` on edit; status transitions `draft → active` on approve, `active → retracted` on retract.
  - `sources_registry.enabled` toggle (bounded live-state).

**Scope OUT.**
- No LangGraph workflow logic (owned by U3–U6).
- No forecast generation (U6).
- No LLM calls from the API tier (all LLM calls happen in the worker tier).
- No Cognito integration at MVP (Cloudflare Access only; Cognito is documented post-MVP upgrade).
- No mobile app (Requirements §12 out of scope).
- No multi-user auth / RBAC (single operator model).
- No Grade View (FR-DASH-6) and Event Calendar Editor (FR-DASH-8) at Sprint 6 — those slip to Sprint 7 per workflow-plan §4.

**Requirements traceability.**
- FRs owned: FR-DASH-1..10, FR-HRG-5 (single-action UX), FR-ADMIN-1..5, FR-EC-3 (draft-event promote UI), FR-EC-4 (supersedes rows on edit).
- NFRs owned: NFR-PERF-2 (p95 page load ≤ 3s), NFR-SEC-3 (authenticated ingress).
- User stories delivered: US-7.1..9 (dashboard views), US-10.1 (source registry admin), US-10.2 (audit log view), US-10.3 (kill-switch UI trigger), US-10.4 (secrets rotation hook), US-10.6 (ingestion runs history), plus US-11.1..5 (accessibility, response times, screen reader — MVP takes minimum-viable posture: semantic HTML + basic ARIA; formal WCAG audit is post-MVP).

**Owns.**
- FastAPI application (`backend/src/api/`).
- FastAPI routers (one file per resource: forecasts, facts, conflicts, events, backtest, sources, ingestion_runs, ops, review_queue, health).
- Cloudflare Access JWT middleware (`backend/src/api/middleware/auth.py`).
- Pydantic v2 request/response schemas (`backend/src/api/schemas/`).
- S3 signed URL generator for raw snapshot drill-through (`backend/src/api/util/s3_signer.py`).
- Next.js 15 frontend (`frontend/`).
- React components (`frontend/src/components/`).
- Next.js app-router pages (`frontend/src/app/`).
- Playwright end-to-end smoke tests (`frontend/tests/e2e/`).
- OpenAPI 3.1 spec auto-generated by FastAPI + consumed by frontend via `openapi-typescript` codegen (`frontend/src/lib/api-types.ts`).

**Consumes.**
- U1 outputs: Fargate API task, ALB, Cloudflare Tunnel connector, Secrets ARN for Cloudflare Access JWT verification key.
- U2 outputs: all read models (`price_facts`, `forecasts`, `conflicts`, `event_calendar`, `sources_registry`, `ingestion_runs`, `llm_calls`, `backtest_runs`, `human_review_actions`) via SQLAlchemy sessions + read-only views.
- U3, U4, U5, U6 outputs: data written to `articles`, `price_facts`, `conflicts`, `forecasts` — read via U2.
- U7 outputs: backtest run reports (S3 signed URLs for the Markdown report; JSON for the summary table).
- U9 outputs: kill-switch SSM parameter (U8 toggles it via `POST /ops/kill-switch`).

**Language / stack.**
- Backend: Python 3.12, FastAPI 0.114.x, Pydantic v2, SQLAlchemy 2.0.x, `httpx` 0.27.x (for S3 signing), `pyjwt` ≥ 2.9 (JWT verification).
- Frontend: Node.js 20, Next.js 15, React 19, TypeScript 5.5, Recharts 2.13.x, Tailwind CSS 3.4, `openapi-typescript` 7.4.
- Package manager: `pnpm` 9.x for frontend; `pip` + `pyproject.toml` for backend.

**Directory structure (owned by U8).**
```
himalayan-arb/
  backend/
    Dockerfile                          # python:3.12-slim + FastAPI + uvicorn
    pyproject.toml
    src/
      __init__.py
      main.py                           # FastAPI app instance + startup
      api/
        __init__.py
        routers/
          __init__.py
          forecasts.py
          facts.py
          conflicts.py
          events.py
          backtest.py                   # routes owned here; logic delegated to U7
          sources.py
          ingestion_runs.py
          ops.py
          review_queue.py
          health.py
        middleware/
          __init__.py
          auth.py                       # Cloudflare Access JWT verifier
          correlation_id.py             # propagates corr_id header
          logging.py                    # structured JSON access logs
        schemas/
          __init__.py
          forecast.py                   # Pydantic v2 request/response models
          fact.py
          conflict.py
          event.py
          source.py
          ops.py
        util/
          __init__.py
          s3_signer.py                  # signed URLs for raw_snapshot_s3
          pagination.py                 # cursor-based paginator
    tests/
      unit/
        test_auth_middleware.py         # JWT verification + 401 on missing token
        test_pagination.py
        test_s3_signer.py
        test_schemas.py                 # Pydantic validation on happy + sad path
      integration/
        test_forecast_endpoints.py      # against a real DB with seed forecasts
        test_review_queue_flow.py       # POST /forecasts/{id}/review end-to-end
        test_conflict_resolve_flow.py
        test_event_editor_flow.py       # PUT /events creates supersedes row + audit
  frontend/
    Dockerfile                          # node:20-alpine + Next.js standalone
    package.json
    pnpm-lock.yaml
    tsconfig.json
    next.config.js
    tailwind.config.js
    src/
      app/                              # app router
        layout.tsx
        page.tsx                        # home
        forecasts/[commodity]/[grade]/page.tsx
        facts/page.tsx
        conflicts/page.tsx
        events/page.tsx
        events/editor/page.tsx
        backtest/page.tsx
        review-queue/page.tsx
        admin/
          sources/page.tsx
          costs/page.tsx
          audit-log/page.tsx
      components/
        ForecastCard.tsx
        EvidenceChain.tsx
        StalenessBanner.tsx
        ConfidenceBadge.tsx
        ReviewQueueRow.tsx
        ConflictSideBySide.tsx
        GradeSpreadIndicator.tsx
        EventCalendarDiff.tsx
      lib/
        api-client.ts                   # fetch wrapper with auth cookie propagation
        api-types.ts                    # openapi-typescript codegen output
    tests/
      unit/                             # component tests via vitest + testing-library
      e2e/                              # Playwright end-to-end smoke tests
        forecast_drilldown.spec.ts      # login -> forecast -> evidence -> S3
        review_queue_approve.spec.ts
        conflict_resolve.spec.ts
```

**External libraries (pinned).**
```
# backend
fastapi>=0.114,<0.115
uvicorn[standard]>=0.30,<0.31
pydantic>=2.8,<3.0
sqlalchemy>=2.0,<2.1
pyjwt[crypto]>=2.9,<3.0
httpx>=0.27,<0.28
boto3>=1.35,<2.0
pytest>=8.3,<9.0
pytest-asyncio>=0.24,<0.25

# frontend
next@15.0.0
react@19.0.0
react-dom@19.0.0
typescript@5.5.4
recharts@2.13.0
tailwindcss@3.4.13
openapi-typescript@7.4.2
@playwright/test@1.48.0
vitest@2.1.2
@testing-library/react@16.0.1
```

**Interface contracts.**
- **Consumes U1:** ALB DNS + Cloudflare Tunnel wiring; Secrets Manager for JWT verification key.
- **Consumes U2:** all read views + write endpoints for `human_review_actions`, `forecasts.review_status`, `conflicts.resolution_status`, `event_calendar` (insert with `supersedes`), `sources_registry.enabled` toggle.
- **Consumes U3/U4/U5/U6:** read via DB (no direct API contract — U8 is a downstream reader of their DB writes).
- **Consumes U7:** `GET /backtest/latest` returns JSON from `backtest_runs`; report Markdown fetched from S3 via signed URL.
- **Produces to U9:** `POST /ops/kill-switch` toggles the SSM parameter `/nepricer/kill-switch/scheduler`; U9's alert dispatcher reads this on every SQS long-poll.
- **Produces to operators (via UI):** authenticated web app on the Cloudflare Tunnel hostname.

**Failure isolation.**
- Cloudflare Tunnel disconnect → dashboard unreachable; U9 alarm fires; fallback documented in ops runbook: `cdk deploy` an ALB with a temp public-IP allowlist for the operator's IP.
- Next.js SSR error → React error boundary renders a diagnostic card, not a blank page; error logged to CloudWatch.
- Slow query → indexes per App Design §7; p95 page load ≤ 3s enforced by NFR-PERF-2; slow queries logged to Postgres `pg_stat_statements` and surfaced in Admin.
- Session expiry during a review action → the action is idempotent (same `forecast_id + action` = no-op on second submit); UI reprompts for re-auth.
- Auth bypass attempt → middleware rejects any request lacking a valid Cloudflare Access JWT; HTTP 401.
- FastAPI worker crash → uvicorn restarts; ALB health check routes traffic to healthy instances (only 1 task at MVP — brief downtime accepted per NFR-AVAIL-1).

**Test strategy.**
- **Unit tests:** target ≥ 80% coverage on `backend/src/api/`; ≥ 70% on `frontend/src/components/` (visual/logic tests via vitest + testing-library).
- **Backend integration tests:** against a testcontainer Postgres with seed forecasts + conflicts + events; assert all endpoints return correct pagination + filters + auth behavior.
- **Auth middleware test:** unauthenticated request → 401; valid JWT → 200; expired JWT → 401 with a specific error code.
- **Review-queue flow test:** create a `pending_review` forecast → `POST /forecasts/{id}/review {action:approve}` → assert `review_status='human_approved'`, `human_review_actions` row written, SNS message published to U9.
- **Event editor flow test:** `PUT /events/{id}` → new row with `supersedes` inserted, old row's `superseded_at` stamped, audit row written.
- **Playwright end-to-end:** login → forecast timeline → click evidence expander → click fact → S3 signed URL opens with correct raw HTML. Run against a full docker-compose stack.
- **p95 load test:** synthetic 100 concurrent users hitting `/forecasts` → assert p95 ≤ 3 seconds (NFR-PERF-2).
- **Backtest inclusion:** U8 provides the read views for the Backtest Results page; e2e test asserts a fixture backtest run renders correctly.

**Acceptance gate (concrete checklist).**
- [ ] Operator can log in (via Cloudflare Access), view current cardamom Bold 1w forecast, drill from forecast → evidence facts → S3 raw snapshot in ≤ 4 clicks.
- [ ] Operator can resolve a conflict from the Conflicts Panel end-to-end (`resolution_status` transitions `pending_human → committed` + `human_review_actions` row).
- [ ] Operator can approve a pending forecast from the Review Queue in one click; `review_status` transitions `pending_review → human_approved`; if badge=HIGH, U9 dispatches Telegram alert.
- [ ] Operator can edit an active event via `/events/editor` → new row with `supersedes` created; diff view shows before/after; audit row written.
- [ ] Grade View flags Jumbo Jet outside `0.93 ± 0.03` visually.
- [ ] Staleness Panel highlights red if days-since-last-Tier-1 > commodity threshold.
- [ ] Dashboard p95 page load ≤ 3 seconds on Forecast Timeline (NFR-PERF-2).
- [ ] Unauthenticated request returns HTTP 401 (FR-DASH-10) — verified on every endpoint except `/health`.
- [ ] `POST /ops/kill-switch {enable: true}` toggles SSM parameter; U9 worker's next SQS long-poll skips scheduled runs.
- [ ] LLM cost dashboard shows daily/weekly/monthly split by model and phase (FR-ADMIN-5).
- [ ] Playwright e2e forecast-drill smoke test passes.

**Estimated LOC + time.** ~2,500 lines FastAPI code + ~4,500 lines Next.js/React code + ~1,500 lines tests. 10–14 person-days (L). Sprint 6 delivers the 6 must-have views + review-queue; Sprint 7 delivers Grade View + Event Calendar Editor.

**Risks specific to this unit.**
1. **Next.js 15 + FastAPI + Cloudflare Access wiring is 3 unfamiliar things at once for a solo operator** — mitigation: use Next.js middleware for the Access JWT check; keep pages purely server-rendered (SSR only, no client-side data fetching); deploy Cloudflare Tunnel as a sidecar container in the API Fargate task, not as a separate service.
2. **Deferred views (Grade View, Event Calendar Editor) risk permanent deferral if Sprint 7 slips** — mitigation: Sprint 7 has explicit deliverables locking these in; if Sprint 8 buffer is consumed, Grade View is a nice-to-have and can be delivered post-MVP.
3. **Cloudflare Access identity → `human_review_actions.actor` format** (Open Question #12) — currently anticipated to be the email in the JWT `sub` claim; if misconfigured, the audit trail loses human-readability. Mitigation: fall back to `user_id`; verify identity format in Sprint 6 with a live Cloudflare Access test config.

---

### U9: Alerting & Ops

**Purpose.** Operational surface — CloudWatch alarms mapped to the 7 alert types (FR-ALERT-1..7); Telegram Bot delivery with SNS→email fallback; kill-switch config flag that halts scheduled runs; LLM cost dashboard (Langfuse embed); secrets rotation UI hook (FR-ADMIN-4); ops runbook (≤ 5 pages, NFR-MAINT-1); alert-fatigue dedup within 24 hours per alert type.

**Scope IN.**
- Alert dispatcher module: `alert(severity, alert_type, message, deep_link) -> bool` — invoked from the worker on relevant events.
- 7 alert types (FR-ALERT-1..7):
  - A1: HIGH forecast published — `info` severity, Telegram + email (FR-ALERT-4).
  - A2: Staleness — `warn`, days-since-last-Tier-1 > commodity threshold (FR-ALERT-2).
  - A3: Ingestion failure — `critical`, 3-consecutive fails per source (FR-ALERT-3).
  - A4: INR/NPR peg break — `critical`, `abs(rate/100 - 1.60) > 0.02` (FR-ALERT-5).
  - A5: DGFT-notice match — `warn`, with source URL deep link (FR-ALERT-6).
  - A6: LLM cost overrun — `warn`, daily SUM(`cost_usd`) > $8 (FR-ALERT-7).
  - A7: Review-queue depth — `warn`, > 10 items for 48h.
- Additional operational alarm (not counted in the 7 but wired):
  - A8: Anthropic 5xx error rate > 20% for 15 min — `critical` (supports NFR-AVAIL-3).
- Telegram Bot integration via `python-telegram-bot` 21.x; bot token in Secrets Manager (`nepricer/telegram-bot-token`).
- SNS topic `nepricer-alerts` with two subscribers: Telegram-relay Lambda + email.
- Kill-switch mechanism: SSM parameter `/nepricer/kill-switch/scheduler` (bool); worker checks on every SQS long-poll and skips scheduled runs if `true`.
- CloudWatch alarms wired to metrics:
  - `LLMCostPerDay` — scheduled Lambda queries `llm_calls` daily, emits metric, alarm at $8.
  - `IngestionSuccessRate` — per source, threshold 3 consecutive failures.
  - `DLQDepth` — per queue, threshold > 0.
  - `ReviewQueueDepth` — count of `pending_review` + `pending_human` + `draft` events, threshold 10 for 48h.
  - `ForecastPublishRate` — daily count, sanity-check lower bound.
  - `StalenessDays` — per commodity, threshold per-commodity (7 for cardamom, 5 for ginger, 30 for amriso).
  - `LLMCallErrorRate` — 5xx rate on Anthropic API.
- Langfuse self-hosted in the API Fargate task container (SQLite backend at MVP); UI exposed at `/langfuse` behind Cloudflare Access.
- LLM cost dashboard endpoint (`GET /ops/costs`) — U8 renders; U9 provides the aggregation SQL.
- Alert-fatigue dedup: per-alert-type dedup within 24h — implemented in the alert dispatcher via an in-memory LRU + optional DB persistence.
- Correlated alert collapse: source-dark → staleness → forecast-FLAT is ONE correlated alert, not three (implemented via a correlation-key check).
- Ops runbook ≤ 5 pages (NFR-MAINT-1) in `ops/runbook.md`.
- Failure playbooks for top 5 delivery risks (workflow-plan §8) in `ops/failure-playbooks/`.
- Secrets rotation UI hook (FR-ADMIN-4) — button on Admin dashboard triggers `POST /admin/secrets/{name}/rotate` which invokes AWS SDK to rotate the secret; audit row written.
- Ingestion expansion (Sprint 7 secondary scope): Sprint 7 delivers both U9's alerting + U3's ginger/amriso adapter expansion + U8's Grade View + Event Calendar Editor. U9 owns the alerting only.

**Scope OUT.**
- No LangGraph node code (U3–U6 own).
- No dashboard React components (U8 owns).
- No LLM prompt code (U4–U6).
- No new tables (all metrics derived from existing `llm_calls`, `ingestion_runs`, `forecasts`, `conflicts`, `human_review_actions`).
- No PagerDuty/Slack integration at MVP (Telegram + email only).

**Requirements traceability.**
- FRs owned: FR-ALERT-1..7 (all seven alerts), FR-ADMIN-3 (audit log view — U8 renders; U9 provides the data query), FR-ADMIN-4 (secrets rotation), FR-ADMIN-5 (LLM cost dashboard data).
- NFRs owned: NFR-OBS-1 (Langfuse self-hosted), NFR-OBS-2 (`llm_calls` writes — indirect ownership; U4/U5/U6 write, U9 aggregates), NFR-OBS-3 (`ingestion_runs` aggregation — U3 writes, U9 aggregates), NFR-OBS-4 (CloudWatch metrics), NFR-MAINT-1 (ops runbook ≤ 5 pages).
- User stories delivered: US-8.1 (Telegram alert), US-8.2 (ingestion failure alert), US-8.3 (LLM cost alert), US-8.4 (INR/NPR peg alert), US-8.5 (DGFT-notice alert), US-9.1 (staleness alert), US-9.2 (LLM cost dashboard), US-9.3 (token budget alert), US-9.4 (kill-switch), US-10.4 (secrets rotation).

**Owns.**
- Alert dispatcher (`worker/src/ops/alert_dispatcher.py`).
- Telegram bot integration (`worker/src/ops/telegram_bot.py`).
- SNS publisher (`worker/src/ops/sns_publisher.py`).
- Kill-switch checker (`worker/src/ops/kill_switch.py`).
- Cost aggregation SQL (`worker/src/ops/cost_aggregator.py`).
- CloudWatch metric emitter (`worker/src/ops/metrics.py`).
- CDK stack additions: CloudWatch alarms, SNS topic, Telegram Lambda, Langfuse container definition, all merged into `infra/stacks/observability.py`.
- Ops runbook (`ops/runbook.md`).
- Failure playbooks (`ops/failure-playbooks/*.md`).
- Secrets rotation endpoint handler (delivered as U8 route with U9 business logic in `backend/src/api/routers/ops.py` — co-owned).

**Consumes.**
- U1 outputs: SNS topic ARN, Secrets Manager for Telegram bot token, CloudWatch log groups, SSM parameter for kill-switch.
- U2 outputs: `llm_calls` reader (cost aggregation), `ingestion_runs` reader (failure detection), `forecasts` reader (publish rate), `conflicts` reader (queue depth), `human_review_actions` reader (audit trail).
- U3 outputs: `ingestion_runs.status` — U9 detects 3 consecutive failures.
- U5 outputs: `conflicts` — U9 detects queue depth.
- U6 outputs: HIGH-badge `auto_published` transitions — SNS message triggers Telegram alert.
- U8 outputs: `POST /ops/kill-switch` invokes U9's kill-switch toggle.
- External: Telegram Bot API, AWS SNS, AWS SSM Parameter Store, AWS CloudWatch.

**Language / stack.**
- Python 3.12.
- `python-telegram-bot` 21.x.
- `boto3` ≥ 1.35 (SNS, CloudWatch, SSM).
- Langfuse (self-hosted Docker image `langfuse/langfuse:2.x`; SQLite backend at MVP).

**Directory structure (owned by U9).**
```
himalayan-arb/
  worker/
    src/
      ops/
        __init__.py
        alert_dispatcher.py             # alert() function + dedup + correlation
        telegram_bot.py                 # python-telegram-bot wrapper
        sns_publisher.py                # SNS publish helper
        kill_switch.py                  # SSM parameter checker
        cost_aggregator.py              # SUM(cost_usd) queries
        metrics.py                      # CloudWatch put_metric_data
        peg_break_checker.py            # INR/NPR abs deviation check (invoked by C.3 forex path)
        alarms/
          __init__.py
          staleness.py                  # per-commodity threshold checker
          consecutive_failures.py       # 3-consecutive-fail per source
    tests/
      unit/
        test_alert_dispatcher.py        # dedup within 24h; correlated collapse
        test_telegram_bot.py            # send + retry + SNS-email fallback
        test_kill_switch.py             # SSM read + cache
        test_cost_aggregator.py         # daily/weekly/monthly split
        test_peg_break_checker.py       # 1.62 -> alarm, 1.60 -> no alarm
      integration/
        test_ingestion_failure_flow.py  # 3 consecutive fails -> Telegram fires
        test_high_forecast_alert.py     # HIGH auto_published -> Telegram + deep link
  infra/stacks/observability.py         # ADDITIONS: CloudWatch alarms, SNS topic, Telegram Lambda (co-owned)
  ops/
    runbook.md                          # <= 5 pages per NFR-MAINT-1
    failure-playbooks/
      DR1-source-api-dies.md
      DR2-extraction-quality-below-bar.md
      DR3-cost-overrun.md
      DR4-solo-operator-burnout.md
      DR5-scope-creep.md
```

**External libraries (pinned).**
```
python-telegram-bot==21.6
boto3>=1.35,<2.0
aws-lambda-powertools>=3.3,<4.0        # for Telegram-relay Lambda
pytest>=8.3,<9.0
```

**Interface contracts.**
- **Consumes U1:** SNS topic ARN (`nepricer-alerts`), SSM parameter path (`/nepricer/kill-switch/scheduler`), Secrets ARN for Telegram bot token, CloudWatch log groups.
- **Consumes U2:** `llm_calls` reader, `ingestion_runs` reader, `forecasts` reader, `conflicts` reader, `human_review_actions` reader.
- **Consumes U3:** on ingestion failure, C.3 emits metric `IngestionConsecutiveFailures{source_id}`; U9 alarms on `>= 3`. On INR/NPR forex ingest, U9's `peg_break_checker` runs synchronously and publishes SNS if triggered.
- **Consumes U6:** on HIGH-badge auto_published transition, U6 publishes SNS directly to `nepricer-alerts` (Open Question #13 resolution biased toward direct SNS emit rather than CDC via `pg_logical`).
- **Consumes U8:** `POST /ops/kill-switch` invokes SSM `PutParameter`; `POST /admin/secrets/{name}/rotate` invokes AWS SDK `RotateSecret`.
- **Produces to operators:** Telegram messages, SNS emails; CloudWatch dashboard `nepricer-mvp` accessible via console.
- **Produces to U3:** kill-switch value read on every SQS long-poll — `true` skips scheduled runs.

**Failure isolation.**
- Telegram API unreachable → SNS→email fallback fires automatically; alerts still delivered.
- Langfuse OOM (SQLite growing) → alarm on Langfuse container memory > 80%; migration to Langfuse Cloud Hobby free-tier is the documented recovery path.
- Kill-switch stuck ON → operator resets via SSM console or CLI; documented in ops runbook.
- Cost alert false-positive on backtest days → daily $8 threshold is per-day; backtest runs are scheduled off-peak; alert message includes cost breakdown link so operator can whitelist a day.
- SNS topic misconfigured → CloudWatch alarms fire but Telegram doesn't deliver — smoke test on every deploy verifies alarm→SNS→Telegram round-trip.
- Alert-fatigue accumulation → per-alert-type dedup within 24h prevents cascade; correlation-key check collapses source-dark → staleness → forecast-FLAT to one alert.

**Test strategy.**
- **Unit tests:** target ≥ 85% coverage on `worker/src/ops/`.
- **Alert dispatcher dedup test:** fire the same alert type twice in 1h → only first delivered; wait 25h + fire → new alert delivered.
- **Correlated collapse test:** simultaneous source-dark + staleness + forecast-FLAT alerts → only one Telegram message sent, referencing the root cause.
- **Telegram+SNS fallback test:** mock Telegram API 5xx → SNS email fires; assert both fallback paths tested.
- **Kill-switch test:** flip SSM parameter → next `list_scheduled_sources` call returns empty list; worker skips runs.
- **Peg-break test:** feed NRB Forex rate 1.62 → alarm fires; 1.60 → no alarm.
- **3-consecutive-failure integration test:** inject 3 failed `ingestion_runs` for one source → `IngestionConsecutiveFailures` metric hits 3 → alarm → Telegram delivered.
- **Cost aggregator test:** fixture `llm_calls` with $10 across 5 days → daily aggregation reports $2/day.
- **Backtest inclusion:** U9 does not directly contribute historical events; it is validated by end-to-end integration in Sprint 7 acceptance.

**Acceptance gate (concrete checklist).**
- [ ] Test Telegram alert reaches operator's Telegram bot within 60 seconds of synthetic trigger.
- [ ] Fire the same alert type twice in 1 hour → dedup ensures only one message delivered (verified via test SNS subscription).
- [ ] Inject 3 consecutive `ingestion_runs.status='failed'` for one source → `IngestionConsecutiveFailures` metric alarm fires → Telegram + email delivered.
- [ ] Inject NRB Forex rate 1.62 (peg deviation 1.25%) → alarm fires; 1.605 (0.31%) → no alarm.
- [ ] Fire HIGH-badge auto_published transition → Telegram alert delivered with dashboard deep link `https://<host>/forecasts/{id}`.
- [ ] DGFT keyword-match test: fixture DGFT PDF with "HS 0908" → SNS message published; Telegram delivered.
- [ ] LLM cost > $8 daily → `LLMCostPerDay` alarm fires; email + Telegram delivered.
- [ ] Review-queue depth > 10 for 48h → alarm fires.
- [ ] `POST /ops/kill-switch {enable: true}` → SSM parameter updated; next worker long-poll skips scheduled runs (verified via log inspection).
- [ ] Langfuse dashboard accessible at `/langfuse` behind Cloudflare Access; shows non-zero LLM call counts.
- [ ] `POST /admin/secrets/{name}/rotate` succeeds; audit row written; secret rotation Lambda invoked.
- [ ] Ops runbook is ≤ 5 pages (word count verified); 5 failure playbooks exist.

**Estimated LOC + time.** ~1,200 lines of ops code + ~800 lines of tests + ~1,000 lines of CDK additions + ops runbook + 5 failure playbooks. 5–7 person-days (M).

**Risks specific to this unit.**
1. **Telegram bot token leak** — operator's Telegram bot could be spammed if the token is exposed. Mitigation: Secrets Manager storage, 90-day rotation cadence, no logging of the token value.
2. **Alert fatigue if dedup fails** — mitigation: unit tests cover dedup + correlated collapse; smoke test on every deploy verifies alarms don't cascade.
3. **Langfuse self-host cost creep** — SQLite backend grows unboundedly; container OOM. Mitigation: memory alarm at 80%; migration path to Langfuse Cloud Hobby documented; retention policy on Langfuse (30 days) matches CloudWatch log retention.

---

## 3. Repository Root Layout (final)

The definitive mono-repo structure at `/home/ec2-user/environment/himalayan-arb/`:

```
himalayan-arb/
+-- backend/                # FastAPI - dashboard API tier (U8)
|   +-- Dockerfile
|   +-- pyproject.toml
|   +-- src/                # FastAPI app + routers + middleware + schemas
|   +-- tests/              # unit + integration for API endpoints
|
+-- worker/                 # LangGraph agents + ingestion + scheduled jobs (U3-U7, U9)
|   +-- Dockerfile          # python:3.12-slim + playwright chromium
|   +-- pyproject.toml
|   +-- src/
|   |   +-- main.py         # entrypoint: SQS long-poll loop
|   |   +-- ingestion/      # U3 - source adapters, fetch nodes
|   |   +-- extraction/     # U4 - Haiku tool-calls, Pydantic schemas
|   |   +-- reconciliation/ # U5 - conflict detection, Sonnet resolution
|   |   +-- forecasting/    # U6 - 4-layer hybrid, confidence formula
|   |   +-- backtest/       # U7 - harness, scoring, reports, CLI
|   |   +-- ops/            # U9 - alerts, kill-switch, cost aggregations
|   +-- tests/              # unit + integration for worker
|
+-- frontend/               # Next.js 15 dashboard (U8)
|   +-- Dockerfile          # node:20-alpine + Next.js standalone
|   +-- package.json
|   +-- pnpm-lock.yaml
|   +-- next.config.js
|   +-- src/
|   |   +-- app/            # app router pages
|   |   +-- components/     # ForecastCard, EvidenceChain, ...
|   |   +-- lib/            # api-client, api-types (openapi-typescript)
|   +-- tests/              # vitest unit + Playwright e2e
|
+-- infra/                  # AWS CDK v2 Python (U1)
|   +-- app.py
|   +-- cdk.json
|   +-- requirements.txt
|   +-- stacks/
|   |   +-- network.py         # U1
|   |   +-- data.py            # U1
|   |   +-- compute.py         # U1
|   |   +-- scheduler.py       # U1 base; U3/U5/U6 add per-source rules
|   |   +-- secrets.py         # U1
|   |   +-- observability.py   # U1 base; U9 adds alarms + Langfuse + Telegram Lambda
|   |   +-- auth.py            # U1
|   +-- tests/
|   +-- scripts/
|       +-- post-deploy-verify.py
|
+-- shared/                 # Python shared library - models, prompts, rules, source registry (U2 owns skeleton; U4/U5/U6 contribute prompts)
|   +-- pyproject.toml      # shared package: 'nepricer_shared'
|   +-- nepricer_shared/
|   |   +-- __init__.py
|   |   +-- models/         # U2 - SQLAlchemy 2.x + Pydantic v2 mirrors
|   |   +-- db/             # U2 - session factory, fact_store, forecast_store, event_calendar_store
|   |   +-- util/           # U2 - dates (BS+Gregorian), hashing, correlation IDs
|   |   +-- rules/          # U6 - YAML DSL rule set (v1.yaml) + loader
|   |   +-- prompts/
|   |   |   +-- extraction/     # U4 - Haiku system prompt + test corpus
|   |   |   +-- reconciliation/ # U5 - Sonnet system prompt
|   |   |   +-- forecasting/    # U6 - Sonnet reasoning + adversarial prompts
|   +-- tests/
|
+-- migrations/             # Alembic migration chain (U2)
|   +-- env.py
|   +-- alembic.ini
|   +-- versions/
|       +-- 2026_07_01_0001_initial_schema.py
|       +-- ... (10 migrations total per U2)
|
+-- tests/                  # Cross-cutting integration + backtest (U7 + cross-cutting)
|   +-- backtest/
|   |   +-- fixtures/           # U7 - historical-shocks.yaml (E1..E12)
|   |   +-- integration/
|   +-- integration/            # cross-unit end-to-end tests (owned by whichever sprint executes them)
|   |   +-- test_ingest_to_extract_to_forecast.py
|   +-- security/               # PII scan CI job (U2 owns test)
|
+-- scripts/                # Utility scripts (co-owned)
|   +-- db-seed.py              # U2 - idempotent seed loader
|   +-- db-audit-privileges.py  # U2 - nightly privilege drift check
|   +-- (other one-off scripts as needed)
|
+-- ops/                    # Ops runbook + failure playbooks (U9)
|   +-- runbook.md          # <= 5 pages per NFR-MAINT-1
|   +-- failure-playbooks/
|
+-- docker-compose.yml      # Local dev: Postgres 16 + LocalStack 3.7 (U1)
+-- .github/workflows/      # CI/CD
|   +-- ci.yml              # U1 base; every unit contributes tests
|   +-- backtest.yml        # U7
|   +-- deploy.yml          # U1
|
+-- .backtest-baseline.json # U7
+-- pyproject.toml          # workspace root (imports backend/, worker/, shared/)
+-- README.md               # cross-cutting
+-- aidlc-docs/             # this documentation (governed by AI-DLC)
```

### 3.1 Top-level folder ownership matrix

| Folder | Primary owner | Contributors |
|---|---|---|
| `backend/` | U8 | — |
| `worker/` | U3 (framework); U4, U5, U6, U7, U9 (each `src/{name}/` subdir) | — |
| `frontend/` | U8 | — |
| `infra/` | U1 | U3 (adds source-specific EventBridge rules to `scheduler.py`); U5, U6 (add cron rules for reconciliation + forecast); U9 (adds alarms + SNS + Telegram Lambda to `observability.py`) |
| `shared/` | U2 (skeleton + models + db + util) | U4 (`prompts/extraction/`), U5 (`prompts/reconciliation/`), U6 (`prompts/forecasting/` + `rules/`) |
| `migrations/` | U2 | — |
| `tests/` | U7 (`backtest/`), cross-cutting integration owned by executing sprint | — |
| `scripts/` | U2 for DB scripts; other one-offs owned by whichever unit needs them | — |
| `ops/` | U9 | — |
| `docker-compose.yml` | U1 | Each unit contributes services (backend, worker, frontend) as their images build |
| `.github/workflows/` | U1 (`deploy.yml` + `ci.yml` skeleton); U7 (`backtest.yml`) | Each unit adds test steps to `ci.yml` |
| `.backtest-baseline.json` | U7 | — |
| `README.md` | Cross-cutting (each unit updates on their sprint) | — |

**Directory-conflict audit:** No two units own the same path. Where a file has multiple contributors (e.g., `infra/stacks/scheduler.py`, `infra/stacks/observability.py`, `shared/nepricer_shared/prompts/`), a single unit owns the skeleton and other units add clearly-scoped subsections. Merges are managed by workflow-plan sprint ordering — no two units modify the same file in the same sprint.

### 3.2 The `shared/` rationale

The `shared/` Python package (`nepricer_shared`) is a first-class first-party library, NOT a loose collection of common utilities. It exists because:

1. **The backend API and the worker share ~40% of code** — Pydantic + SQLAlchemy models, prompts, rule engine, cost aggregator, date utilities. Duplicating this between `backend/src/` and `worker/src/` invites drift; publishing it as a mono-repo-internal package with a `pyproject.toml` gives a single source of truth.
2. **Prompts are versioned, tested, and evaluated** — treating them as first-class Python modules (with `vN.py` version naming) rather than free-form strings enables prompt-diff CI, prompt-cache-key stability, and precision-eval fixtures per prompt version.
3. **Rules are versioned too** — the YAML DSL under `shared/nepricer_shared/rules/v1.yaml` is `effective_at`-aware; backtest replay must load the rule set as it existed on the event date. Storing rules in `shared/` with git-sha versioning gives us exactly this property.
4. **The `models/` submodule is the schema-truth source** — every downstream unit imports these; a change to the Postgres schema forces a coordinated change to `shared/nepricer_shared/models/`, which forces a coordinated change to every dependent unit's tests. This is a feature, not a bug: schema drift is caught by CI.
5. **Multi-container deploy without duplication** — the `backend` Docker image installs `shared` as a package; the `worker` Docker image also installs `shared` as a package. Both images share the same tested code without either being the "primary" home.
6. **Divergence from Application Design §11.1** — the App Design proposed a `backend/` package that contained BOTH the API and the worker as one Python codebase, with `worker/` being a thin Dockerfile wrapper. The user's explicit repo layout separates these into `backend/` (API only) and `worker/` (agents + ingestion + scheduled jobs). The `shared/` library is the mechanism that reconciles this: the two service directories become slim, and the substantive code moves into `shared/`. This is a deliberate, user-directed structural choice — documented in workflow-plan §7 as the mono-repo shape.

---

## 4. Dependency Graph (ASCII, validated)

**Format compliance:** uses only `+`, `-`, `|`, `<`, `>`, `v`, `^`, spaces, and alphanumerics — no Unicode box-drawing characters (per `.kiro/aws-aidlc-rule-details/common/ascii-diagram-standards.md`).

```
                            +-----------------------------+
                            | U1: Infra Foundation        |
                            | (Sprint 1)  ROOT             |
                            +-----------------------------+
                                          |
                                          | provides RDS, S3,
                                          | SQS, Fargate, Secrets,
                                          | SSM, CloudWatch
                                          v
                            +-----------------------------+
                            | U2: Core Schema and         |
                            |     Migrations              |
                            | (Sprint 1, parallel to U1)  |
                            +-----------------------------+
                                          |
                                          | provides models,
                                          | fact_store,
                                          | forecast_store,
                                          | seed data
                                          |
                +-------------------------+-------------------------+
                |                         |                         |
                v                         v                         v
      +------------------+     +------------------+       +------------------+
      | U3: Ingestion    |     | U8 API read      |       | (no direct dep;  |
      | Agent            |     | paths for facts, |       |  U8/U9 wait for  |
      | (Sprint 2)       |     | conflicts, ...   |       |  Sprint 6 / 7)   |
      +------------------+     +------------------+       +------------------+
                |                                                   
                | raw articles via S3 + SQS extract-queue           
                v                                                   
      +------------------+                                          
      | U4: Extraction   |                                          
      | Agent            |                                          
      | (Sprint 3)       |                                          
      +------------------+                                          
                |                                                   
                | writes price_facts + event_facts                  
                |                                                   
                +----------------+                                  
                |                |                                  
                v                v                                  
      +----------------+ +----------------+                         
      | U5: Reconcili- | | U6 needs facts |                         
      | ation Agent    | | from U4        |                         
      | (Sprint 3-4)   | |                |                         
      +----------------+ +----------------+                         
                |                |                                  
                | conflicts +    |                                  
                | resolution     |                                  
                v                v                                  
                +----------------+                                  
                |                                                   
                v                                                   
      +---------------------------+                                 
      | U6: Forecasting Agent     |                                 
      | (Sprint 4)                |                                 
      +---------------------------+                                 
                |                                                   
                | forecast function under test                      
                v                                                   
      +---------------------------+                                 
      | U7: Backtest Harness      |    <---- HARD GATE              
      | (Sprint 5)                |                                 
      +---------------------------+                                 
                |                                                   
                | trust gate passed:                                
                | aggregate hit-rate >= 55%                         
                v                                                   
      +---------------------------+                                 
      | U8: Dashboard and API     |                                 
      | (Sprint 6)                |                                 
      +---------------------------+                                 
                |                                                   
                | dashboard live; U9 alerts                         
                | need dashboard deep-link URLs                     
                v                                                   
      +---------------------------+                                 
      | U9: Alerting and Ops      |                                 
      | (Sprint 7, plus ingestion |                                 
      |  expansion for ginger +   |                                 
      |  amriso from U3)          |                                 
      +---------------------------+                                 
                |                                                   
                v                                                   
      +---------------------------+                                 
      | Build and Test hardening  |                                 
      | (Sprint 8)                |                                 
      +---------------------------+                                 
```

### 4.1 Critical path

The **critical path** (longest dependency chain from root to MVP Definition of Done) is:

```
U1 -> U2 -> U3 -> U4 -> U5 -> U6 -> U7 -> U8 -> U9 -> Build+Test
```

This has 10 hops (including Build+Test) and consumes the full 8-sprint timeline. Every unit on this path is a hard blocker for what follows; no shortcut exists.

### 4.2 Non-critical-path dependencies

- **U8 depends on U3/U4** for read paths (dashboard shows `ingestion_runs`, `articles`, `price_facts`, `conflicts`) but not for its core deliverable — U8's Sprint 6 acceptance requires only U2 (schema exists), U5 (conflicts exist), U6 (forecasts exist).
- **U9 depends on U3/U5/U6/U8** because the alert types themselves reference `ingestion_runs`, `conflicts`, `forecasts`, and dashboard deep-links. Nothing prevents U9 from being partially scaffolded earlier, but its acceptance gate (7 alert types unit-tested end-to-end) requires all upstream units to be live.
- **U7 depends on U2 + U6** — it does NOT depend on U3/U4/U5 directly, but historically the fact store must be populated for a meaningful backtest to run. Sprint 5's backtest uses fixture data (curated `historical-shocks.yaml`) plus a snapshot of the live fact store as of Sprint 5.

### 4.3 Hard sequential constraints (no bypass)

- U2 MUST precede U3, U4, U5, U6, U7, U8 (schema is the shared contract).
- U3 MUST precede U4 (extraction needs raw content).
- U4 MUST precede U5 (reconciler needs facts to reconcile).
- U4 + U5 MUST precede U6 (forecaster needs reconciled facts).
- **U6 MUST precede U7 with hard gate** — you cannot backtest a forecast function that does not exist. Sprint 5 exists specifically to build this gate.
- U7 MUST precede public-facing U8 use — dashboard should not show forecasts that have not survived backtest.
- U8 MUST precede U9's HIGH-forecast-published alert (FR-ALERT-4) because the alert deep-links to the dashboard forecast card.

---

## 5. Parallelism Opportunities

Once foundation is ready (Sprint 1 complete), some pairs of units are theoretically parallelisable. **However, the solo-operator constraint (NFR-MAINT-1) means practical parallelism is limited to 2 units per sprint at most.** The workflow-plan §4 sprint plan reflects this.

**Parallelisable pairs:**

- **U1 || U2 in Sprint 1** — CDK infra work is independent of schema authoring. Practical parallelism: author U2 migrations locally against a `docker-compose` Postgres container while U1's CDK deploy is running. Run migrations against real RDS as soon as U1 completes.
- **U4 (extraction quality tuning) || U5 (conflict detection SQL) in Sprint 3** — U5's SQL detection layer only needs read access to existing `price_facts`; it does not require U4 to have hit ≥ 90% precision. Tuning U4's 50-snippet Nepali corpus can proceed in parallel with U5's SQL query authoring.
- **U6 Layer A rules || U6 Layer C baseline in Sprint 4** — both are deterministic work independent of the LLM (Layer B) sprint. Author rules in YAML DSL and code the seasonal-naive baseline in parallel.
- **U8 Next.js frontend || U8 FastAPI backend in Sprint 6** — with a stable OpenAPI 3.1 contract, frontend and backend are independent. Codegen via `openapi-typescript` keeps them in sync.
- **U9 alerting || U3 ingestion expansion in Sprint 7** — different code paths, different acceptance gates. Sprint 7 is explicitly a two-track sprint.

**Non-parallelisable (hard sequential, from §4.3 above):**

- U2 must precede U3–U8.
- U3 must precede U4.
- U4 must precede U5.
- U4 + U5 must precede U6.
- U6 must precede U7 (HARD GATE).
- U7 must precede U8 public-facing use.
- U8 must precede U9's HIGH-forecast-published alert.

**Multi-session parallelism (if multiple humans or Kiro sessions):**

If future project scaling adds a second contributor, the following parallel-work packages are cleanly separable:

1. **Package P-INFRA:** U1 (Sprint 1) — one contributor owns CDK end-to-end.
2. **Package P-SCHEMA:** U2 (Sprint 1) — one contributor owns Alembic + models + seed.
3. **Package P-INGEST:** U3 (Sprint 2 + Sprint 7 expansion) — one contributor owns all source adapters.
4. **Package P-AGENTS:** U4 + U5 + U6 (Sprints 3–4) — one contributor owns the LLM + LangGraph work.
5. **Package P-BACKTEST:** U7 (Sprint 5) — this can be started in Sprint 4 once U6 Layer B is codable; can run parallel to U6 tuning.
6. **Package P-UI:** U8 (Sprint 6) — one contributor owns Next.js + FastAPI.
7. **Package P-OPS:** U9 (Sprint 7) — one contributor owns alerting + runbook.

Solo-operator MVP does NOT rely on this parallelism; it is documented as a scaling option.

---

## 6. Cross-Cutting Concerns

Cross-cutting concerns and their unit ownership. Each concern has a **primary owner** (who authors the pattern) and **consumers** (every unit that must adopt it).

### 6.1 Logging conventions

**Owner:** U1 (baseline structured-JSON logging library in `shared/nepricer_shared/util/logging.py` — U2's `shared` skeleton hosts the module; the log config lives in every service's `main.py`).

**Pattern:**
- Format: JSON per line.
- Required fields: `timestamp` (ISO 8601 UTC), `level`, `logger`, `message`, `correlation_id`, `service` (`api` or `worker`).
- Optional context fields: `forecast_id`, `run_id`, `source_id`, `article_id`, `conflict_id`, `phase`, `error_type`, `duration_ms`.
- Sink: CloudWatch Logs, one log group per service (`/ecs/nepricer-api`, `/ecs/nepricer-worker`).
- Retention: 30 days at MVP (per NFR-COST-1).

**Consumers:** all units. Every unit that writes logs must use the shared `get_logger(__name__)` factory and emit structured JSON.

### 6.2 Correlation IDs

**Owner:** U1 (correlation-ID propagation module in `shared/nepricer_shared/util/correlation.py`).

**Pattern:**
- Every EventBridge Scheduler fire generates a `corr_id = uuid4()`.
- Propagated through SQS message attributes to worker → LangGraph run context → downstream nodes → LLM calls → DB writes → dashboard trace links.
- FastAPI middleware `correlation_id.py` (owned by U8) reads inbound `X-Correlation-ID` header or generates a new UUID; propagates to all downstream logs and DB writes for that request.

**Consumers:** all units. `llm_calls.correlation_id`, `ingestion_runs.correlation_id`, and log records all carry it.

### 6.3 Error handling patterns

**Owner:** U1 (shared exception hierarchy in `shared/nepricer_shared/util/errors.py`).

**Pattern:**
- Base exception: `NepricerError`.
- Subclasses: `IngestionError`, `ExtractionError`, `ReconciliationError`, `ForecastingError`, `BacktestError`, `AuthError`, `ConfigError`, `LLMBudgetError`, `DenylistViolationError`.
- Every LangGraph node wraps its business logic in a try-except that:
  1. Logs the exception with `correlation_id` + `error_type`.
  2. Writes a diagnostic to the relevant DB table (e.g., `ingestion_runs.error_message`).
  3. Reraises for LangGraph to move to error state (returns to SQS for retry).
- FastAPI global exception handler converts `NepricerError` subclasses to appropriate HTTP status codes (401 for `AuthError`, 429 for `LLMBudgetError`, 500 for others) with a structured JSON error body.

**Consumers:** all units.

### 6.4 Config management

**Owner:** U1 (shared config loader in `shared/nepricer_shared/util/config.py`).

**Pattern:**
- All config via environment variables at container start.
- 12-factor style: no config files in production.
- `pydantic-settings` v2 for type-checked env-var loading with defaults.
- Named config objects: `IngestionConfig`, `ExtractionConfig`, `ForecastingConfig`, `OpsConfig` — each unit imports only what it needs.

**Consumers:** all units.

### 6.5 Secrets access

**Owner:** U1 (Secrets Manager slots exist); the runtime accessor pattern is `shared/nepricer_shared/util/secrets.py`.

**Pattern:**
- Fargate task execution role has `secretsmanager:GetSecretValue` on the 8 secret ARNs.
- Secrets injected as environment variables at container start (Fargate `secrets` field in task def).
- Application code reads env vars, NEVER Secrets Manager directly at runtime — this avoids per-request Secrets Manager API calls (cost + latency) and gives a single audit trail via CloudTrail on container-start.
- Rotation: 30-day AWS-managed for DB credentials; 90-day manual for Anthropic + Tavily; annual for Telegram bot token; manual on Access config change for Cloudflare Access JWT key.

**Consumers:** every unit that consumes external APIs or the DB.

### 6.6 LLM cost tracking

**Owner:** U9 (aggregation logic in `worker/src/ops/cost_aggregator.py`).

**Pattern:**
- Every LLM invocation (U4 Haiku, U5 Sonnet reconcile, U6 Sonnet reason + adversarial) writes an `llm_calls` row with `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_creation_tokens`, `cost_usd`, `model`, `phase`, `prompt_template_version`, `correlation_id`, `called_by_run_id`, `called_by_forecast_id`.
- Belt-and-braces: same data ALSO exported to Langfuse via OTLP asynchronously. If Langfuse is down, DB row still exists.
- Daily aggregation via a scheduled Lambda (owned by U9): `SELECT DATE_TRUNC('day', called_at), SUM(cost_usd) FROM llm_calls WHERE called_at > NOW() - INTERVAL '30 days' GROUP BY 1`.
- Metric `LLMCostPerDay` emitted to CloudWatch; alarm threshold $8 (FR-ALERT-7).
- Dashboard endpoint `GET /ops/costs` exposes aggregation grouped by `model`, `phase`, `day`.
- Per-forecast cost breakdown via `SELECT * FROM llm_calls WHERE called_by_forecast_id = ...` (US-9.2).

**Consumers:** U4, U5, U6 write; U8 reads for dashboard; U9 aggregates + alarms.

### 6.7 Prompt versioning and cache-key stability

**Owner:** Each agent unit owns its own prompts, but the versioning convention is standardised: `shared/nepricer_shared/prompts/{phase}/vN.py`.

**Pattern:**
- Every prompt file exports a module-level constant `PROMPT_VERSION = '2026-07-04-v1'` and `PROMPT = """..."""`.
- The `PROMPT_VERSION` string is written to `llm_calls.prompt_template_version` on every LLM call.
- Prompt-cache markers are set at fixed block boundaries: `system_prompt + tool_schema + grade_taxonomy_digest` is the static prefix with 1-hour TTL; per-invocation content follows uncached.
- Backtest cache-key hashes `prompt_template_version` — changing the prompt invalidates all cached backtest LLM outputs (which is the desired behavior: prompt change requires re-verification).

**Consumers:** U4, U5, U6.

### 6.8 Rule versioning

**Owner:** U6 (rule set in `shared/nepricer_shared/rules/v1.yaml`).

**Pattern:**
- Rules are YAML documents with fields: `rule_id`, `commodity`, `direction`, `magnitude_hint`, `trigger` (structured predicate), `effective_from`, `superseded_at` (nullable), `notes`.
- Rule set is git-sha versioned; `rule_set_hash` is computed at load time and stored on forecasts via `structural_rules_fired`.
- Backtest filters rules by `effective_from < event_date AND (superseded_at IS NULL OR superseded_at > event_date)`.

**Consumers:** U6 authors + evaluates rules; U7 backtest reads with time-gate filter.

### 6.9 S3 raw-snapshot key conventions

**Owner:** U3 (writer in `worker/src/ingestion/snapshot_writer.py`).

**Pattern:**
- Bucket: `nepricer-raw-snapshots-<account>-us-east-1`.
- Key format: `{yyyy}/{mm}/{dd}/{source_slug}/{sha256}.{ext}`.
- Content-hashed → collision-free + replay-safe.
- Bucket policy denies `s3:PutObject` overwrite (versioning enabled + bucket-owner-enforced ownership).
- Retention: 24 months via lifecycle policy.

**Consumers:** U3 writes; U4 reads for LLM tool-call context; U7 backtest asserts every historical event's raw snapshot is still fetchable; U8 signs URLs for dashboard drill-through.

### 6.10 Point-in-time (PIT) query wrapper

**Owner:** U2 (`shared/nepricer_shared/db/fact_store.py::query_pit()`).

**Pattern:**
- Signature: `query_pit(as_of: datetime, commodity, grade=None, market=None, freshness_days=None) -> list[PriceFact]`.
- Filters: `observed_at < as_of AND ingested_at < as_of` (strict less-than).
- Rule/calendar filter analog: `effective_at <= as_of AND (superseded_at IS NULL OR superseded_at > as_of)`.
- **Enforced as the ONLY read path** during backtest runs. U7's code paths lint-fail if any raw `session.execute(select(PriceFact))` appears; only `fact_store.query_pit()` is allowed.

**Consumers:** U6 (production forecast reads use `query_pit(as_of=now())`); U7 backtest reads (with `as_of=event_date - 1 day`).

### 6.11 Feature flags

**Owner:** U9 (SSM parameters under `/nepricer/features/`).

**Pattern:**
- Feature flags stored as SSM parameters (bool or string enum).
- Known flags at MVP:
  - `/nepricer/kill-switch/scheduler` — halts scheduled worker runs (US-9.4).
  - `/nepricer/features/adversarial-pass-enabled` — allow disabling adversarial pass for cost control.
  - `/nepricer/features/bedrock-fallback` — env-var-like toggle (also `LLM_PROVIDER` env var supported per NFR-AVAIL-3).
- Worker reads on every SQS long-poll; cached in-process for 60 seconds to avoid Parameter Store rate-limit.

**Consumers:** any unit that adds a feature flag consumes this pattern.

---

## 7. MVP vs Post-MVP Content Per Unit

Every unit has a phased scope. MVP delivers the minimum to hit the 8-item Definition of Done in workflow-plan §6; Post-MVP defers items to later releases. This section makes every deferral explicit.

### U1: Infra Foundation

- **MVP:** Single-AZ RDS, no NAT gateway, single Fargate task per service, Cloudflare Tunnel + Access, AWS-managed KMS, docker-compose local dev.
- **Post-MVP:** Multi-AZ RDS + failover automation; Cognito Hosted UI replacing Cloudflare Access; customer-managed KMS keys (cost tradeoff — $1/key/month); VPC Interface Endpoints for SQS/Secrets/CloudWatch; cross-region DR (backup snapshot copy).

### U2: Core Schema & Migrations

- **MVP:** All 12 tables + 13 enums + `pg_partman` monthly partitions + pgvector column (unused for retrieval) + append-only privileges + PIT indexes + 10 initial seed migrations.
- **Post-MVP:** Backfill of `articles.body_embedding` via Voyage AI `voyage-3-lite`; HNSW index becomes queryable for RAG analogue retrieval (Ref 04-§3.5); TimescaleDB migration considered if row volume outgrows `pg_partman` (deferred indefinitely — 15k rows/month is far from the ceiling).

### U3: Ingestion Agent

- **MVP (Sprint 2):** Spices Board Large Cardamom + Kathmandu Post (cardamom keywords) + DGFT + NRB Forex.
- **MVP (Sprint 7):** Agmarknet Ginger API + Kalimati homepage + Kalimati Excel backfill + Nepal Customs FTS + MoALD annual + HimalPress + Nepali Times + Rising Nepal.
- **Post-MVP:** Nepal Customs quarterly PDFs (parseable structured extraction); DGFT policy scraping deeper than notification page; Twitter/X, Facebook, WhatsApp (ToS-blocked at MVP, permanently deferred); e-NAM (denied at MVP, review post-MVP); manual price-report submission form for exporter/co-op partners (Risk R3 mitigation from Requirements §11 — no partner identified at MVP scope); 50+ Tier-3 news source expansion; adaptive rate limiting.

### U4: Extraction Agent

- **MVP:** Haiku 4.5 tool-calling on HTML article content; species disambiguation; grade normalisation; primary-source-ID resolution; JSON schema validation; news-keyword event drafting.
- **Post-MVP:** PDF text extraction for full Nepal Customs quarterly reports (MVP does keyword-scanning only for DGFT PDFs); prompt A/B testing framework; automated prompt optimisation via Anthropic's Prompt Playground; multilingual eval on Hindi + Bengali news sources (MVP is English + Nepali only); embedding generation on articles (post-MVP once RAG analogue retrieval is turned on).

### U5: Reconciliation Agent

- **MVP:** Sonnet 4.6 conflict resolution with fact-ID citation requirement; anchor-grade human routing; cascade cap enforcement; five legitimate-difference categories.
- **Post-MVP:** Per-commodity divergence thresholds tuned against 30 days of live data (Open Question #6); commodity-specific conflict prompts (currently one prompt covers all commodities); auto-escalation on repeated same-source disagreements; historical conflict pattern learning.

### U6: Forecasting Agent

- **MVP:** 4-layer hybrid with 25 initial rules; Layer B Sonnet 4.6; Layer C seasonal-naive; confidence formula (5-subscore geometric mean); adversarial second-pass; freshness gate; defer-to-baseline; grade anchor-and-spread; token budget kill; HIGH-badge review-gate.
- **MVP scope limits:**
  - Cardamom **Bold + Jumbo Jet** as published tiles; Ordinary computed via spread but tile deferred.
  - Ginger **Fresh + Dried A** as published tiles.
  - Amriso **monthly seasonal outlook** only (no 1w/2w per FR-FCST-3).
- **Post-MVP:** Cardamom Ordinary published tile; adversarial-pass 0.15 downgrade coefficient recalibrated against backtest; embedding-based analogue retrieval (Ref 04-§3.5 `rag_retrieve_analogues`); RAG with pgvector activated; 3-month directional forecasts (FR-FCST-2 explicitly out-of-scope MVP); daily point-price forecasts (out-of-scope MVP).

### U7: Backtest Harness

- **MVP:** 12-event replay (E1–E12 per Requirements §2.6) with 6 metrics per event; leakage-diff test; CI regression gate at 5pp threshold; LLM output cache; per-event Markdown + JSON reports; aggregate + held-out subset scoring.
- **Post-MVP:** Extended event set (post-2026 events as they occur); rolling backtest (walk-forward validation with a moving window instead of a fixed 12-event fixture); prompt-cost caching in a shared team cache (currently single-account S3); Monte Carlo backtest for confidence interval on aggregate hit-rate.

### U8: Dashboard & API

- **MVP (Sprint 6):** 6 must-have views — Forecast Timeline, Source Drill-Down, Conflicts Panel, Staleness Panel, Review Queue, Backtest Results. Cloudflare Access auth.
- **MVP (Sprint 7):** Grade View + Event Calendar Editor.
- **Post-MVP:** Cognito Hosted UI + full RBAC (multi-user); Streamlit fallback UI (documented — see App Design §14.6); WCAG AA formal audit; mobile responsive (MVP is desktop-only per Requirements §12); dark mode; forecast comparison view (side-by-side historical); chart export to CSV/PNG.

### U9: Alerting & Ops

- **MVP:** 7 alert types + A8 Anthropic-error alarm; Telegram + SNS email; kill-switch; LLM cost dashboard; secrets rotation UI; alert-fatigue dedup within 24h; correlated collapse; ops runbook ≤ 5 pages; 5 failure playbooks.
- **Post-MVP:** PagerDuty integration; Slack integration; on-call rotation (single-operator makes this moot at MVP); alert-priority routing (critical → phone call via Twilio); anomaly detection on cost curves (currently threshold-based only); Langfuse Cloud Hobby migration (from self-hosted SQLite).

---

## 8. Definition of 'Unit Complete'

The following generic acceptance criteria apply to EVERY unit. In addition to the unit-specific acceptance-gate checklist in §2, a unit is not marked complete until all of the following are true:

- [ ] **All FRs and NFRs in the unit's traceability list have passing automated tests.** For every FR-<id> or NFR-<id> claimed in the unit's "Requirements traceability" block, at least one test file exists that verifies the FR is met, and the test is green in CI.
- [ ] **Unit test coverage ≥ tier-specific target** (measured via `pytest-cov` for Python, `vitest --coverage` for TypeScript):
  - Infra tier (U1): ≥ 80% on CDK code.
  - Data tier (U2): ≥ 90% on models + query helpers.
  - Agent tier (U3, U4, U5, U6): ≥ 85% on core logic; U6 is ≥ 90% due to correctness stakes.
  - Ops tier (U7, U9): ≥ 85%.
  - UI tier (U8): backend ≥ 80%; frontend ≥ 70% (visual component coverage lower bar).
- [ ] **Integration tests pass against local `docker-compose` stack.** For every unit that touches DB/S3/SQS/SNS, an integration test runs against Postgres 16 + LocalStack via `docker-compose up`.
- [ ] **Dockerfile builds and image runs.** Unit's container image (if any) builds without warnings on `docker build`; running the image executes the unit's entrypoint and passes a smoke test (health check for services; `--help` for CLIs).
- [ ] **Unit-level README exists** at the unit's primary directory root (e.g., `worker/src/ingestion/README.md`) covering: purpose, local-run instructions, key modules, test commands, common failure modes.
- [ ] **Feature-flag gating** — if the unit changes user-visible behavior (dashboard, alerts, forecast publish), it is deployed behind a feature flag or `enabled` toggle so a bad ship can be reverted without redeploy.
- [ ] **CloudWatch metrics wired** — unit emits the metrics listed in its scope (per App Design §13.4).
- [ ] **`ci.yml` includes the unit's test suite** — the unit's tests run automatically on every PR.
- [ ] **Manual acceptance-gate checklist walk** — the checklist in the unit's §2 block is walked with the operator; every item is checked with cited evidence (log line, DB query result, screenshot, or command output). No self-certification.
- [ ] **Audit log entry** — approval of the unit is recorded in `aidlc-docs/audit.md` with ISO 8601 timestamp and the operator's exact approval text (per AI-DLC core-workflow.md).

---

## 9. Construction Order Confirmation

**Build order matches workflow-plan.md §4 exactly:**

| Sprint | Weeks | Units delivered | Acceptance gate |
|---|---|---|---|
| 1 | 1 | U1 + U2 (in parallel) | `cdk deploy` ≤ 30 min; seed data loaded; PIT indexes verified; bill ≤ $5. |
| 2 | 1 | U3 (Cardamom Tier-1 only: Spices Board + Kathmandu Post + DGFT + NRB) | 5 consecutive Spices Board runs; `robots.txt` clean; S3 replay works; DGFT drafts events. |
| 3 | 1 | U4 (full) + U5 (start) | 50-snippet precision ≥ 85%; Amomum-Elettaria + cascade tests green; ≥ 1 conflict row in trailing 7 days. |
| 4 | 1 | U5 (complete) + U6 (Layers A, B, C, D + confidence + adversarial) | First live cardamom Bold 1w + 2w forecasts with ≥ 3 evidence-fact-IDs; adversarial pass stored; defer-to-baseline verified. |
| 5 | 1 | U7 (HARD GATE) | 12-event replay; leakage-diff green; aggregate hit-rate ≥ 55%; CI regression job wired. |
| 6 | 1 | U8 (6 must-have views + FastAPI + Cloudflare Access) | Operator can drill forecast → evidence → S3 in ≤ 4 clicks; review queue single-action works; p95 ≤ 3s; 401 on no-auth. |
| 7 | 1 | U9 (full) + U3 expansion (ginger + amriso adapters) + U8 (Grade View + Event Calendar Editor) | Test Telegram alert ≤ 60s; 7 alert types tested; ginger + amriso forecasts publish; backtest hit-rate ≥ 58%; DGFT-drafted event promotable via UI. |
| 8 | 1 | Buffer + Build & Test hardening | All 8 items in §6 MVP DoD checked with cited evidence; cost review ≤ $200; regression CI green; ops runbook ≤ 5 pages. |

**Dependency violation check.** For each cross-unit dependency listed in §4.3:

- U2 precedes U3–U8: ✅ Sprint 1 delivers U2; U3–U8 start Sprint 2 or later.
- U3 precedes U4: ✅ Sprint 2 delivers U3 Sprint-2 sub-scope; Sprint 3 starts U4.
- U4 precedes U5: ✅ Sprint 3 delivers U4 (with U5 starting in parallel — but U5's conflict detection SQL doesn't depend on U4 completion; U5 completion is Sprint 4).
- U4 + U5 precede U6: ✅ Sprint 4 delivers U5 completion + U6.
- U6 precedes U7: ✅ Sprint 4 delivers U6; Sprint 5 delivers U7.
- U7 precedes U8: ✅ Sprint 5 delivers U7; Sprint 6 delivers U8.
- U8 precedes U9 HIGH-forecast alert: ✅ Sprint 6 delivers U8; Sprint 7 delivers U9.

**No dependency violations detected.** The build order is internally consistent.

---

## 10. Open Questions Deferred to Functional Design

These are questions the Application Design and Units Generation stages deliberately did not resolve. Per-unit Functional Design during Construction phase owns each one. This list is a subset of App Design §15's 15 open questions, re-attributed by owning unit.

### U1 (Infra Foundation)
- **O-U1-1:** Cloudflare Tunnel connector image pin — specific digest to lock (currently unpinned). *Functional Design in Sprint 1.*
- **O-U1-2:** RDS parameter group values for `pg_partman` `shared_preload_libraries` — coordinated with U2. *Sprint 1.*

### U2 (Core Schema & Migrations)
- **O-U2-1:** `hijri-converter` library version and edge-case handling for years where Ramadan spans a Gregorian year-boundary (from App Design §15 #10 partially). *Sprint 1.*
- **O-U2-2:** Bikram Sambat conversion library API design (from App Design §15 #9). Wrapping API in `shared/nepricer_shared/util/dates.py`. *Sprint 1.*
- **O-U2-3:** Post-MVP: pgvector embedding backfill strategy — batched job design (from App Design §15 #15). *Deferred beyond MVP.*

### U3 (Ingestion Agent)
- **O-U3-1:** Kalimati Excel workbook parsing details for 2080/2081/2082 BS workbook layouts (from App Design §15 #8). *Sprint 2.*
- **O-U3-2:** Final Kathmandu Post URL regex patterns and keyword-filter regex (from App Design §15 #5). *Sprint 2.*
- **O-U3-3:** Playwright pool size + memory bounds if we scale to > 1 worker (currently pool=1). *Sprint 7 or post-MVP.*

### U4 (Extraction Agent)
- **O-U4-1:** Final wording of the Extraction Agent system prompt (App Design §15 #1). *Sprint 3.*
- **O-U4-2:** Prompt caching block granularity — exact block boundaries for 1-hour TTL vs 5-min ephemeral cache (App Design §15 #11). *Sprint 3.*
- **O-U4-3:** Devanagari-transliteration fallback strategy in `grade_normaliser.py`. *Sprint 3.*

### U5 (Reconciliation Agent)
- **O-U5-1:** Final wording of the Reconciliation Agent system prompt (App Design §15 #2). *Sprint 3.*
- **O-U5-2:** Per-commodity conflict divergence thresholds (Cardamom > 10%, Ginger > 15%, Amriso > 20% are tentative) — calibrate against 30 days of live data (App Design §15 #6). *Sprint 5-6.*

### U6 (Forecasting Agent)
- **O-U6-1:** Final wording of the Forecasting Agent system prompt (Layer B) (App Design §15 #3). *Sprint 4.*
- **O-U6-2:** Exact mathematical shape of each subscore in the confidence formula — linear vs exponential decay for `freshness_score`, etc. (App Design §15 #4). *Sprint 4.*
- **O-U6-3:** Adversarial-pass "materially compelling" threshold — is it Sonnet self-judge, separate reconciler, or keyword-based? (App Design §15 #7). *Sprint 4.*
- **O-U6-4:** Layer A rule format v1 — YAML DSL evaluator vs Python decorators vs SQL (App Design §15 #10). Tentatively YAML DSL. *Sprint 4.*
- **O-U6-5:** CDC vs direct SNS emit for HIGH-forecast-published trigger (App Design §15 #13). Tentatively direct SNS emit from U6 code. *Sprint 4.*

### U7 (Backtest Harness)
- **O-U7-1:** Backtest cache-key design — exact hash algorithm and cache invalidation rules (App Design §15 #14). *Sprint 5.*
- **O-U7-2:** Held-out subset methodology — whether E5, E7 stay held-out beyond Sprint 5 (currently yes per Requirements §11 R8). *Sprint 5 review.*

### U8 (Dashboard & API)
- **O-U8-1:** Cloudflare Access user identity → `human_review_actions.actor` field format — email vs user_id (App Design §15 #12). *Sprint 6.*
- **O-U8-2:** WCAG accessibility posture at MVP — minimum-viable semantic HTML + ARIA. Formal audit deferred post-MVP. *Sprint 6.*
- **O-U8-3:** Rate limiting on the API tier if operator's Cloudflare Access is compromised (single-operator, low risk at MVP). *Deferred.*

### U9 (Alerting & Ops)
- **O-U9-1:** Alert-fatigue dedup persistence — in-memory LRU vs DB-backed (currently in-memory with correlation-key check). *Sprint 7.*
- **O-U9-2:** Correlated collapse implementation — root-cause identification algorithm. *Sprint 7.*
- **O-U9-3:** Langfuse retention policy (currently 30 days matching CloudWatch). *Sprint 7.*

**None of these open questions block MVP shipping.** They are all sized to fit inside the per-unit Sprint Functional Design step in the Construction phase, per AI-DLC discipline.

---

---

## 11. FR/NFR Coverage Addendum (explicit closure of residual items)

The primary traceability lives inside each unit's block in §2. This addendum records the residual FR/NFR items whose coverage was implicit and now made explicit.

| Item | Requirement summary | Owning unit(s) | Where it lives |
|---|---|---|---|
| **FR-EC-5** | Event calendar queryable by `(active_in_window, commodity_scope, region_scope)` at every forecast run | U2 (query API) + U6 (consumer) | `shared/nepricer_shared/db/event_calendar_store.py::active_in(...)`; U6 invokes on every `generate_forecast` run; forecast audit trail includes list of active events at run time. |
| **FR-EC-6** | Ramadan lead-time trigger (T-30) fires annually on lunar-adjusted date | U2 (seed) | Annual `hijri-converter` seed script (App Design §8.2); Open Question O-U2-1 covers library version + edge cases. Acceptance: 2027 Ramadan T-30 verified. |
| **FR-HRG-3** | Ad-hoc events created by ingestion agent require human approval before affecting forecasts | U3 + U4 (create draft) + U8 (promote UI) + U6 (only reads `status='active'`) | U3/U4 write `status='draft'`; U6's `event_calendar_store.active_in(...)` filters `WHERE status='active'` (draft events do NOT fire rules); U8's `POST /events/{id}/approve` promotes draft to active. |
| **FR-HRG-6** | No trading action is ever automated — negative capability | **No unit owns** (this is the point) | Enforced at design level: no unit's Scope IN mentions broker integration or order-execution code paths. Documented as a permanent guardrail; any Sprint 6+ code review that introduces a broker API call MUST be rejected. (App Design §16.3, §1.3 design principle 4, §14.5.) |
| **NFR-AVAIL-2** | Production-hardened tier: Multi-AZ RDS + dual Fargate tasks; RTO ≤ 15 min | U1 (post-MVP upgrade path) | U1 §7 documents Multi-AZ + dual-Fargate as post-MVP; MVP is Single-AZ per NFR-AVAIL-1. Explicit deferral. |
| **NFR-COST-2** | Production-hardened total cost ≤ USD $600/month | U1 (documented) + U9 (cost dashboard) | Post-MVP target; MVP hard ceiling is NFR-COST-1 ($200/mo). U9 cost dashboard is the mechanism to monitor whether the post-MVP tier stays within $600. |
| **NFR-COST-4** | LLM cost per trace tracked in Langfuse with alerts (FR-ALERT-7) | U9 | §6.6 Cross-Cutting Concerns — LLM cost tracking. Every `llm_calls` row has `cost_usd`, `input_tokens`, `output_tokens`, `cache_read_tokens`; Langfuse OTLP export mirrors the row. FR-ALERT-7 daily $8 alarm wired. |
| **NFR-MAINT-4** | Adding a new source is a DB row + source-adapter class, not a redeploy for existing adapters | U3 | The `sources_registry` design (App Design §7.3, U2's seed) allows adding a row via SQL; U3's `SourceAdapter` protocol makes a new adapter a subclass; U8 admin dashboard can toggle `enabled`. However, brand-new source adapters DO require a container rebuild (new Python code); "no redeploy" applies to enabling/disabling existing adapters and tweaking rate limits/schedules. Acceptance test: toggle `enabled` on an existing adapter via `PATCH /sources/{id}` — no container rebuild needed. |
| **NFR-MAINT-5** | Versioned dependency stack (Python 3.12, LangGraph 0.6.11, Anthropic SDK ≥ 0.60, Postgres 16, pgvector 0.8.x, pg_partman 5.x, Langfuse 3.x, Playwright 1.51+, CDK v2 Python, Fargate 1.4) | All units | Every unit's §2 "External libraries (pinned)" block contains the specific version pin for the libraries it uses. `pyproject.toml` at the mono-repo root enforces the version set. (Note: requirements.md §NFR-MAINT-5 references Streamlit 1.4x — the user's Next.js 15 lock overrides this per workflow-plan §7 and App Design §14.6, which is why this units doc does not pin Streamlit.) |

**Consequence:** All 83 FRs and 28 NFRs from Requirements v1.0 are now traceable to either a unit's traceability list (primary path) or this addendum (explicit residual closure). No FR/NFR is uncovered.

---

*End of Units Generation Document. Awaiting user approval before CONSTRUCTION PHASE begins.*
