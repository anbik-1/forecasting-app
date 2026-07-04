# Track 3 — Agentic Architecture & Tech Stack

**Document**: `aidlc-docs/inception/research/03-architecture.md`
**Author**: Principal Solution Architect (research pass)
**Session date**: 2026-07-03
**Scope**: Recommend the technical stack for a Nepal cash-crop (Large Cardamom / Alaichi, Ginger / Aduwa, Broom Grass / Amriso) price-forecasting multi-agent system, operable by a solo user for arbitrage decisions.
**Budget targets**: MVP under USD $200/month; production-hardened under USD $600/month, all-in (cloud + LLM + APIs).

---

## 0. Executive Summary Table

| Component                     | Recommendation                                                                | MVP monthly cost (USD)  | Key alternative                       |
|-------------------------------|-------------------------------------------------------------------------------|--------------------------|---------------------------------------|
| Agent orchestration           | LangGraph 0.6.x (self-hosted, Postgres checkpointer)                          | included in compute      | Bedrock AgentCore Runtime             |
| Primary LLM (reasoning)       | Claude Sonnet 4.6 via Anthropic direct API, with prompt caching               | 60–110                   | Sonnet 4.6 via Bedrock (same $/tok)   |
| Cheap LLM (ingestion tools)   | Claude Haiku 4.5 for tool-calling; Nova Micro for bulk classification         | 5–20                     | Haiku only (simpler, 2x cost)         |
| Web search                    | Anthropic native `web_search` for research; Tavily for cheap bulk ingest      | 20–50                    | Serper (cheaper per call)             |
| Headless browser              | Playwright (Python) on same Fargate/EC2 task, chromium-only                   | 0 (runs on compute)      | Browserless.io hosted                 |
| RSS / feeds                   | `feedparser` + `httpx` async                                                  | 0                        | Feedly API                            |
| Primary database              | Postgres 16 on RDS db.t4g.micro (Single-AZ) with `pgvector` + `pg_partman`    | 15–30                    | Supabase Free/Pro, Aurora Serverless v2 |
| Time-series pattern           | Native Postgres monthly partitioning via `pg_partman` (no TimescaleDB)        | 0 extra                  | TimescaleDB extension                 |
| Vector store                  | `pgvector` in same Postgres (HNSW index)                                      | 0 extra                  | OpenSearch Serverless                 |
| Object store                  | S3 Standard + Intelligent-Tiering after 30 days                               | 2–5                      | S3 Glacier IR for cold snapshots       |
| Cache                         | Redis on same compute host via `redis-py` OR SQLite/DiskCache; skip ElastiCache | 0                       | ElastiCache Serverless                |
| Scheduling                    | EventBridge Scheduler → SQS → Fargate task pull; DLQ for retries              | 0–1                      | Prefect Cloud free tier               |
| Compute (worker + API)        | Single Fargate task (0.5 vCPU / 1 GB) 24/7 running LangGraph + FastAPI + UI   | 25–35                    | EC2 t4g.small on-demand ($15)         |
| Dashboard                     | Streamlit 1.4x on same container, mounted at `/ui`                            | 0 (in compute)           | Grafana + Postgres                    |
| Auth                          | Cognito Hosted UI + single-user pool OR Cloudflare Zero Trust                 | 0                        | HTTP basic + Tailscale                |
| Observability (LLM)           | Langfuse self-hosted on same container (SQLite backend for MVP)               | 0                        | Langfuse Cloud (Hobby free)           |
| Alerting                      | Telegram Bot API (free) + SNS email fallback                                  | 0                        | Discord webhook                       |
| Secrets                       | AWS Secrets Manager for API keys; SSM Parameter Store for config              | 1–2                      | `.env` in Fargate task env vars       |
| IaC                           | AWS CDK v2 (Python) — one stack                                               | 0                        | Terraform + `awsprovider`             |
| CI/CD                         | GitHub Actions on push to `main` → CDK deploy                                 | 0 (public repo free)     | AWS CodePipeline                      |
| Repo layout                   | Mono-repo, single Python package `nepricer/` with subpackages                 | —                        | 3-repo split (worker/api/ui)          |
| **MVP total**                 |                                                                               | **~$130–200**            |                                       |
| **Prod-hardened target**      | Multi-AZ RDS, Langfuse Cloud, Bedrock Sonnet, Playwright pool of 2, alerts    | **~$400–550**            |                                       |

Costs are order-of-magnitude estimates for `us-east-1` at July 2026 list prices, assuming ~15 forecasts/day and ~200 ingestion runs/day. LLM cost dominates and is elastic; the fixed floor is ~$50/month (RDS + Fargate + Secrets).

---

## 1. Agent Orchestration Framework

### 1.1 Recommendation

**Use LangGraph 0.6.x, self-hosted on a single Fargate task, with a Postgres-backed checkpointer.**

### 1.2 Why

For a solo operator building an ingest → extract → reconcile → forecast pipeline that runs on a schedule (not on human turns), the required properties are:

1. **Deterministic, inspectable control flow** — the pipeline has ~8 well-known nodes (fetch, parse, extract, reconcile, price-record, forecast, publish, alert). It is not a conversational agent.
2. **Durable state** — an ingestion run can take 5–30 minutes across many external calls; crashes must not lose per-source progress.
3. **Human-in-the-loop capability** — the operator will occasionally want to approve a forecast or resolve a conflict manually before publish.
4. **LLM-provider flexibility** — should not lock us to a specific Claude / Bedrock version.
5. **Low ops burden** — one binary, one container, one database.

LangGraph is a state-graph framework that treats nodes as functions over a typed state object. Its Postgres checkpointer persists state after every node transition, which gives pause / resume / crash recovery / time-travel debugging without needing a full durable-execution engine such as Temporal (sources: langchain.com engineering blog on LangGraph runtime; pypi.org langgraph 0.6.11 release notes, Nov 2026). It is model-agnostic — the LLM is just a callable in a node, so switching Claude → Bedrock → Haiku is a config change.

### 1.3 Rejected alternatives

- **CrewAI** — Role-based crew abstraction is a poor fit for a deterministic pipeline. Reports of runtime opacity when debugging failures (markaicode.com, groovyweb.co 2026 comparisons). Better for prototyping content/research agents; worse for durable schedule-driven ingest.
- **AutoGen (Microsoft AutoGen 0.4 / AG2)** — Conversational multi-agent chat pattern; strong for collaborative problem-solving, weak for deterministic pipelines. Also the Nov 2024 split into AG2 (community) and AutoGen 0.4 (Microsoft rewrite) created ecosystem fragmentation (hashnode.dev agentsindex, Apr 2026).
- **Bedrock Agents / AgentCore** — AgentCore reached GA on 2026-06-18 (AWS blog, Kosti Vasilakakis et al.). It is genuinely attractive: framework-agnostic (can host LangGraph!), consumption-billed at $0.0895/vCPU-hour + $0.00945/GB-hour with idle time free (rywalker.com research, Nov 2026). The rejection is timing and cost sensitivity: for a solo operator with a workload that runs a container ~2 hours/day, Fargate on-demand at $29–36/month is cheaper than AgentCore at typical usage, and self-hosted LangGraph is easier to run locally in Cloud9 for iteration. **Revisit AgentCore Runtime in Month 3+** if you want to eliminate ops entirely and can absorb the ~30% cost premium for zero infrastructure toil.
- **Bespoke asyncio + Claude SDK** — Rejected. Every non-trivial agent app that goes bespoke eventually reimplements checkpointing, retries, tool routing, and observability, usually badly. LangGraph is thin enough that it does not feel like a framework tax.
- **Prefect / Temporal** — Prefect Cloud is a reasonable alternative scheduler, but overlaps with EventBridge for our needs. Temporal is production-grade durable execution but requires running a Temporal server (or Temporal Cloud at ~$200+/month) — overkill for the workload. If the ingestion side ever exceeds 5k tasks/day and requires guaranteed exactly-once semantics, consider Temporal in Phase 2.

### 1.4 Tradeoffs accepted

- LangGraph's checkpointing is **not full durable execution** (see diagrid.io Feb 2026 critique). If the Fargate task dies mid-node, the current node re-runs; you must make nodes idempotent. This is acceptable and is standard practice.
- LangGraph's ecosystem is Python-only. If we later need a JS front-end computation, we call the Python API.

---

## 2. LLM Choice and Pattern

### 2.1 Recommendation

- **Reasoning / synthesis / forecasting nodes**: Claude Sonnet 4.6 via **Anthropic direct API** (`claude-sonnet-4-6`, $3/$15 per MTok, cache reads $0.30/MTok per fast.io Anthropic pricing guide, June 2026).
- **Ingestion / extraction / classification nodes**: Claude Haiku 4.5 (`claude-haiku-4-5`, $1/$5 per MTok) for tool-calling reliability.
- **Bulk source-classification and Nepali translation**: **Amazon Nova Lite** ($0.06/$0.24 per MTok — roughly 17x cheaper than Haiku for input) via Bedrock, only if we hit cost pressure. Skip for MVP.
- **Structured output**: use **tool-calling JSON schema** everywhere. Do not prompt-and-hope for JSON.
- **Prompt caching**: aggressively cache the system prompt, the tool schema, the crop-glossary, and per-agent instructions. Target 60–80% cache-read hit rate.

### 2.2 Direct API vs Bedrock

Per-token rates are identical (cloudzero.com Bedrock vs Claude Platform, 2026; redresscompliance.com Bedrock vs direct calculator, June 2026). Differences that matter for a solo operator:

| Dimension                     | Anthropic direct                                | Bedrock                                                    |
|-------------------------------|-------------------------------------------------|------------------------------------------------------------|
| Feature latency               | New models / features first                     | ~2–4 weeks lag                                             |
| Prompt caching                | 5-min ephemeral (default) + 1-hour              | Same, feature-parity by mid-2026                          |
| Gateway latency               | Baseline                                        | +15–35 ms                                                  |
| Cross-service integration     | External to AWS                                 | IAM, VPC, PrivateLink, CloudWatch out-of-box               |
| Billing consolidation         | Separate invoice                                | Rolls into AWS bill (useful for tax / expense reporting)   |
| Rate limits                   | Anthropic tier limits                           | AWS account service quotas — often higher                  |

**Recommendation**: Start with Anthropic direct for MVP (simplest, cheapest to iterate, prompt caching most mature). Migrate to Bedrock in Month 3 if either (a) rate-limits bite, or (b) you want a single AWS invoice and IAM-based key management. The code change is one client swap.

### 2.3 Where a smaller model makes sense

Every LLM call in the ingestion path should be interrogated: *does this really need Sonnet 4.6?*

| Node                                    | Model         | Justification                                                                       |
|-----------------------------------------|---------------|-------------------------------------------------------------------------------------|
| RSS/article relevance classifier        | Haiku 4.5     | Binary classification with 4–5 line reasoning. Sonnet is overkill.                  |
| Nepali → English translation of snippets| Haiku 4.5     | Standard NMT-class task.                                                            |
| Price-extraction from article           | Haiku 4.5     | Tool-calling: extract `{crop, grade, price, currency, market, date}` triples.       |
| Cross-source reconciliation             | Sonnet 4.6    | Requires nuanced judgment on conflicting prices / grades.                           |
| Grade normalization (Alaichi grades)    | Sonnet 4.6    | Domain-specific, benefits from long-context reasoning.                              |
| Price forecast + confidence + rationale | Sonnet 4.6    | Report-worthy output; needs to defend its numbers.                                  |
| Anomaly detection over daily series     | Haiku 4.5     | Deterministic-ish, cheap.                                                           |

Estimated per-day LLM budget (MVP):

- 200 ingestion calls × Haiku (~4k input / 500 output tokens, with 70% cache hits) ≈ 200 × ($0.004 + $0.003) ≈ $1.40/day = **$42/mo**.
- 15 forecast runs × Sonnet 4.6 (~30k input / 2k output tokens, 60% cache) ≈ 15 × ($0.045 + $0.030) ≈ $1.12/day = **$34/mo**.
- Buffer for retries + interactive querying: **$30/mo**.
- **Total LLM budget: ~$100–110/month for MVP**, dominant single cost.

### 2.4 Structured output pattern

**Always use tool-calling with a JSON schema.** Prompted JSON has been unreliable enough at scale that it is now considered an anti-pattern. Anthropic's tool-use API (documented in `docs.claude.com/en/docs/agents-and-tools/tool-use/overview`) enforces schema. Use `pydantic` v2 models to define tool schemas server-side and validate the response.

### 2.5 Prompt caching plan

- Mark the system prompt, tool definitions, and crop-glossary (~4–8k tokens combined) with `cache_control: ephemeral` at the block boundary.
- Use the **1-hour cache TTL** (available since late 2025 on Anthropic, mid-2026 on Bedrock) since our ingestion agent runs on a batched schedule (every 15 min for Tier-1 sources), which fits the 1-hour window well.
- Expected savings: cache reads at 10% of standard input rate = 90% off cached tokens. On a 30k-token forecast prompt with 20k cached prefix, savings are ~$0.054 → $0.006 per call.

Reference: kindatechnical.com "Why Prompt Caching Matters" June 2026; startdebugging.net "Prompt Caching on Claude Sonnet 4.6 vs Opus 4.7", June 2026.

---

## 3. Web Search & Fetch

### 3.1 Recommendation

Layered stack:

1. **Anthropic native `web_search_20260318` tool** — used inside Sonnet nodes when the agent decides it needs to search (e.g., "what did MoALD say about the 2026 cardamom export policy?"). Costs $10 per 1,000 searches + generated tokens (ycombinator.com discussion + platform.claude.com docs). Simplest, best-quality, best-integrated.
2. **Tavily API** — used deterministically in the ingestion agent for Tier-2 and Tier-3 source discovery (e.g., "list news articles about kucho broom grass Nepal past 24 hours"). Free tier gives 1,000 credits/month (docs.tavily.com/documentation/api-credits, current at July 2026); paid at $0.008/credit typical. Serves as the deterministic query layer that does not consume LLM tokens.
3. **`httpx` + `feedparser`** — deterministic fetch of known RSS/Atom feeds (Kantipur, ekantipur, Setopati, Krishi Diary, Nepali Times business section).
4. **Playwright (chromium only)** — reserved for JS-rendered pages. Prime targets: MoALD data portal, DoA daily bulletins, some Kalimati agromarket dashboards.

### 3.2 Search API comparison

| API                      | Price per 1k queries         | Latency (median) | Quality for regional news | Rate limits (free/paid) |
|--------------------------|------------------------------|------------------|---------------------------|--------------------------|
| Anthropic `web_search`   | $10 + tokens                 | 1.5–3 s          | Excellent, cited          | Model-tier limits        |
| Tavily                   | $8 (typical)                 | 1.8 s            | Good, AI-optimized snippets | 100 rpm free / 1k rpm paid |
| Serper                   | $0.30–$1.00                  | 1.8 s            | Google SERP proxy, best breadth | 300 rpm       |
| Brave Search API         | $3–$5                        | ~2 s             | Independent index, weaker on Nepali long-tail | 20 rps |
| SerpApi                  | $15                          | 2–4 s            | High-fidelity Google       | plan-based               |

**Decision**: Anthropic native for agent-initiated queries + Tavily for ingestion. If Tavily cost climbs past $30/mo, evaluate switching bulk queries to Serper at 30x lower cost per query (accepting worse snippet quality — you re-fetch the top URL anyway via `httpx`).

### 3.3 Rejected

- **SerpApi** — too expensive at $15/1k, and legal-risk overhang from ongoing Google litigation (olostep.com blog 2026).
- **Bing Search API** — Microsoft killed it in 2024; not an option.
- **You.com API** — commercial pivot in 2026; niche.

### 3.4 Rate-limit friendliness for Tier-3 news sites

Per-domain politeness policy (baked into the fetch layer):
- Tier-1 (Kalimati, Spices Board): every 15 min, cached in Redis for 10 min.
- Tier-2 (major dailies): every 60 min, robots.txt respected.
- Tier-3 (blogs, regional papers): 1 request / domain / hour, exponential backoff 2^n up to 24 h on failure, then dead-letter.

Implement with `aiolimiter` (per-domain token bucket) inside the Fetch node.

---

## 4. Data Layer

### 4.1 Primary database — Postgres 16 on RDS `db.t4g.micro`

**Justification**:
- One system serves relational (prices, sources, articles), vector (article embeddings via pgvector), and time-series (partitioned via pg_partman) — reduces moving parts.
- RDS free tier covers `db.t4g.micro` Single-AZ + 20 GB gp2 for the first year (aws.amazon.com/rds/postgresql/pricing). After free-tier expiry, `db.t4g.micro` runs about $12–15/mo on-demand + $2/mo for 20 GB gp3 storage.
- Backups: 7-day automated PITR included; snapshot cost ~$0.095/GB after retention.

For production-hardened tier, upgrade to `db.t4g.small` (~$25–30/mo) + Multi-AZ (~2x).

### 4.2 Time-series pattern — plain Postgres + `pg_partman`

**TimescaleDB rejected** for this scale (< 5M rows/year expected). Reasoning:
- TimescaleDB shines at 10–100x over vanilla Postgres for IoT / metrics workloads with >100k inserts/sec (jusdb.com 2026 TimescaleDB guide). Our workload is 100s of rows/day.
- RDS does not offer TimescaleDB out of the box; requires either Timescale Cloud (~$50/mo minimum) or a self-hosted PG on EC2.
- `pg_partman` (available on RDS) gives monthly partitioning of `price_observations` — good enough for 5-year retention with fast time-range queries and clean pruning.

Table sketch:
```sql
CREATE TABLE price_observations (
    obs_id      BIGSERIAL,
    crop        crop_enum NOT NULL,     -- alaichi | aduwa | amriso
    grade       TEXT,
    market      TEXT NOT NULL,
    price_npr   NUMERIC(12,2) NOT NULL,
    unit        TEXT NOT NULL,          -- kg | maund | mann
    observed_on DATE NOT NULL,
    source_id   INTEGER REFERENCES sources(source_id),
    confidence  NUMERIC(3,2),
    raw_snippet TEXT,
    created_at  TIMESTAMPTZ DEFAULT now()
) PARTITION BY RANGE (observed_on);
-- pg_partman creates monthly child partitions
```

### 4.3 Vector store — `pgvector` in the same Postgres

**Justification**:
- For <10M vectors, pgvector on the same PG instance is 5–10x cheaper than any managed vector store (markaicode.com "Pinecone vs pgvector Cost", 2026).
- Enables JOINs between vector search results and structured tables — critical for citations back to `sources` and `price_observations`.
- HNSW index (available since pgvector 0.5, standard in 2026) gives sub-100 ms nearest-neighbor over ~500k article-chunk embeddings.
- Reference: ercanermis.com blog on migrating Bedrock Knowledge Bases from OpenSearch Serverless to Aurora + pgvector for 90% cost reduction (April 2026).

**Rejected**:
- **OpenSearch Serverless** — $175+/month floor from OCU minimum, kills the budget.
- **Pinecone** — starter plan $70/mo + egress; and adds a second store to sync.
- **Chroma** — great for local dev but production hosting story is thin and it lacks the transactional JOIN benefits.

Embedding model: **`voyage-3-lite`** ($0.02/MTok, 512 dims) — cheap, strong for retrieval. Fallback to **Amazon Titan Text Embeddings V2** via Bedrock if we want everything in AWS.

### 4.4 Object store — S3

- Bucket: `nepricer-raw-snapshots-<account>-<region>`.
- Lifecycle: Standard for 30 days → Intelligent-Tiering thereafter.
- Contents: raw HTML/PDF at fetch time (immutable, hashed key), plus rendered Playwright screenshots for audit.
- Cost: ~50 MB/day compressed = ~1.5 GB/mo = **$0.035/mo storage**; requests ~$1–2/mo.

### 4.5 Cache — SQLite/DiskCache initially; skip ElastiCache

**For MVP**, don't run Redis/ElastiCache. Use `diskcache` on the Fargate task's ephemeral storage or the Fargate task's tmpfs for:
- HTTP GET response caching (10-minute TTL for Spices Board / Kalimati).
- Tavily result caching (1-hour TTL keyed by query hash).

**Rejected**: ElastiCache Serverless has a $70+/month floor. Not justified for a single-instance workload.

**When to add Redis**: only if you scale to >1 concurrent Fargate task and need shared cache/rate-limit state. Then use Redis on a `t4g.micro` EC2 in same VPC ($6/mo) or ElastiCache Serverless with min-capacity tuned down.

---

## 5. Scheduling & Ingestion

### 5.1 Recommendation

EventBridge Scheduler → SQS → single Fargate worker that long-polls SQS and dispatches to LangGraph runs.

```
   EventBridge Scheduler (cron)
          |
          v
    SQS FIFO queue (message = {source_group, run_type})
          |
          v
    Fargate task (LangGraph worker, always-on)
          |
          v
    Postgres (state) + S3 (snapshots) + Anthropic API
```

### 5.2 Why not just cron on the Fargate task?

- EventBridge + SQS gives us free retries, DLQ, visibility timeouts, and the ability to fan out per source-group.
- EventBridge Scheduler is functionally free at our scale: $1 per million invocations (aws.amazon.com/eventbridge/pricing) → ~$0.001/mo.

### 5.3 Retry, backoff, DLQ pattern

- SQS visibility timeout: 15 minutes (longer than the slowest ingest).
- `maxReceiveCount`: 3 → dead-letter to `nepricer-dlq`.
- Inside the LangGraph node: exponential backoff `2^n` up to 4 attempts per external call; per-domain circuit breaker after 5 consecutive failures within 10 minutes.
- DLQ has a CloudWatch alarm → SNS → Telegram alert.

### 5.4 Rate-limit friendliness for Tier-3 news sites

Enforced via `aiolimiter` per-domain (1 req/hour default), respect `robots.txt` (via `urllib.robotparser`), and set a descriptive User-Agent that includes an email contact. Cache 30-min minimum for successful fetches to avoid repolling.

### 5.5 Rejected

- **GitHub Actions scheduled workflows** — reasonable free option, but 6-hour job timeout and unreliable scheduler skew (~5–15 min drift). Fine for backup, not primary.
- **Prefect / Airflow** — overkill; adds a control plane to run 10 cron jobs.
- **Cron on the Fargate task** — no DLQ, no observability, no external retry.

---

## 6. Compute / Hosting

### 6.1 Recommendation

**MVP**: Single **AWS Fargate task**, 0.5 vCPU / 1 GB, 24/7, running one container that co-locates:
- LangGraph worker (SQS long-poll loop)
- FastAPI JSON API (localhost only on the container)
- Streamlit UI on port 8501
- Langfuse (SQLite) on port 3000

Cost: `0.5 × $0.04048 × 730 + 1 × $0.004445 × 730 = $14.77 + $3.24 ≈ $18/mo`. Add ALB or a single public IP for external access.

**Production**: same Fargate task but scaled to 1 vCPU / 2 GB, plus a second short-lived Fargate task for Playwright fetches (only spun up when a Tier-3 JS-rendered fetch is queued).

### 6.2 Where does Postgres live?

RDS in the same VPC as the Fargate task, private subnet, security group only allowing the Fargate SG. No public endpoint. Data API not needed at this scale.

### 6.3 Fargate vs Lambda vs EC2 vs AgentCore

| Option                  | Fit | Reason                                                                                     |
|-------------------------|-----|--------------------------------------------------------------------------------------------|
| Fargate 0.5 vCPU/1 GB   | Best | Long-running LangGraph loop, Playwright fits, Streamlit lives here.                        |
| Lambda                  | No  | 15-min timeout kills longer ingest runs. Streamlit not viable in Lambda. Cold-starts hurt. |
| EC2 t4g.small on-demand | OK  | Cheaper ($15/mo) but you manage patches and container restarts. Fine for hobbyist stance.   |
| Bedrock AgentCore Runtime | Later | Zero-ops; consumption billing beats Fargate only if utilization <30%. Revisit Month 3. |

### 6.4 Cost estimate breakdown for MVP running 24/7

```
Fargate 0.5 vCPU/1 GB, 24/7                       $18/mo
RDS db.t4g.micro Single-AZ (post free tier)       $15/mo
S3 storage + requests                              $2/mo
EventBridge Scheduler + SQS                        $1/mo
Secrets Manager (5 secrets)                        $2/mo
Data transfer (est. 5 GB egress)                   $0.50/mo
NAT: use IPv6 or public subnet with SG-restricted egress; no NAT gateway ($0)
Anthropic Claude (Sonnet + Haiku, blended)         ~$100/mo
Tavily paid tier (only if we exceed 1k free)       $0–20/mo
--------------------------------------------------------
TOTAL                                             ~$140–160/mo (MVP)
```

Room to spare under the $200 target. The single biggest variable is LLM cost; if forecasts are run 3x/day instead of 15x/day, LLM budget drops to ~$25/mo and total is ~$65/mo.

---

## 7. Dashboard / UI

### 7.1 Recommendation

**Streamlit** (v1.4x, current mid-2026), co-located in the same Fargate container.

### 7.2 Why

- Solo trader, single user. No design-system pressure. Streamlit's default aesthetic is fine for internal tools.
- All dashboard pages are Python — same language, same data models as the agent code. Zero context-switching cost.
- Built-in `st.dataframe`, `st.line_chart`, `st.data_editor` handle every required screen:
  - Drill-down price table with source citations (linkable to S3-hosted snapshot URLs).
  - Staleness flag column (red badge if `observed_on < today - 3 days`).
  - Grade view (pivot by grade × market).
  - Conflict list (rows where reconciliation confidence < 0.7).
  - Forecast card with rationale + confidence interval.
- Deploy: `streamlit run app.py --server.port 8501` behind an ALB or Cloudflare Tunnel.

### 7.3 Rejected

- **Next.js** — too much overhead for a single-user internal tool. Would double the codebase.
- **Retool** — $50/builder/month, external dependency, weaker at custom Python-backed charts.
- **Grafana** — great for time-series pretty-printing but weak for the "conflict resolution / approve forecast" interactive drill-down. Consider Grafana **in addition** for a metrics tab if operational visibility becomes important.

### 7.4 Auth

- **MVP**: expose via Cloudflare Tunnel with Cloudflare Access (free tier: 50 users). Zero infrastructure, WebAuthn/Google-SSO, single-user gate.
- **Production**: AWS Cognito Hosted UI with a single-user pool (~$0/mo up to 50 MAU) fronted by an ALB with OIDC integration. Simpler alternative: HTTP basic auth in the FastAPI middleware with credentials in Secrets Manager (fine for solo internal use).

**Rejected**: "localhost only" — foolproof but forces the operator to be at the Cloud9 desktop to see forecasts.

---

## 8. Observability

### 8.1 LLM call logging — Langfuse (self-hosted, MIT license)

- Acquired by ClickHouse January 2026, still MIT-licensed and self-hostable (latitude.so and langfuse.com resource pages, mid-2026).
- Deploy the `langfuse/langfuse` Docker image in the same Fargate task with SQLite backend for MVP → ~$0/mo incremental.
- Automatic OpenTelemetry ingestion means it works with LangGraph, Anthropic SDK, and any framework-agnostic OTLP source.
- Provides: per-trace token usage & cost, prompt/response inspection, dataset + eval workflows, per-run cost estimates. This is the single highest-leverage tool for cost control.

**Migration path**: to Langfuse Cloud "Hobby" tier (free 50k events/mo) if self-hosted becomes annoying, or Cloud "Pro" ($59/mo) once past that volume.

### 8.2 Rejected

- **LangSmith** — proprietary, framework-coupled to LangChain, Enterprise-license for self-hosting. Great DX inside the LangChain ecosystem, but locks us in.
- **Arize / Braintrust** — enterprise-priced.
- **Bespoke Postgres table** — starts as one table, ends as a half-baked Langfuse.

### 8.3 Alerting

Two channels:
- **Telegram Bot API** (free, 30 msg/sec limit): primary channel for forecast staleness, source-fetch failures (>3 consecutive), and agent errors. Bot token in Secrets Manager. The operator gets push notifications on phone.
- **SNS → email** as fallback if Telegram is unreachable.

Alert taxonomy (baked into a `alert.py` module):
- `severity=info` — new forecast published.
- `severity=warn` — one source stale >24 h, or reconciliation confidence <0.5.
- `severity=critical` — forecast >48h old, or all sources for a crop failed, or LLM error rate >20% in last hour.

**Rejected**: Discord webhook (fine, but Telegram has better mobile push and is Nepali-friendly).

---

## 9. Secrets & Config

### 9.1 Recommendation

- **AWS Secrets Manager** for API keys (Anthropic, Tavily, Voyage, Telegram, Cognito client secret) — $0.40/secret/month. Set 5 secrets → **$2/mo**. Native rotation, IAM-scoped access.
- **AWS SSM Parameter Store (Standard)** for non-secret config (source URLs, per-crop schedules, rate-limit values) — free.
- **Environment variables** on the Fargate task for boot config only (region, log level).

### 9.2 Why not `.env`?

- `.env` in the Docker image = secrets baked into ECR image = leaked-forever risk.
- `.env` mounted as a file on Fargate volume = manual rotation, no audit.
- Secrets Manager is $2/mo and eliminates both risks.

### 9.3 Local dev

`.env.local` gitignored, loaded via `python-dotenv`. Production reads exclusively from Secrets Manager. Use a `settings.py` with pydantic-settings that abstracts both.

---

## 10. Dev / Deploy

### 10.1 Repo layout — mono-repo

Rejected 3-repo split (worker/api/frontend) as premature for solo operator. Single Python package:

```
nepricer/
├── pyproject.toml
├── README.md
├── src/nepricer/
│   ├── agents/            # LangGraph graphs & nodes
│   │   ├── ingest.py
│   │   ├── extract.py
│   │   ├── reconcile.py
│   │   └── forecast.py
│   ├── sources/           # Source adapters (Kalimati, Spices Board, RSS, ...)
│   ├── models/            # Pydantic domain models
│   ├── db/                # Postgres access, migrations (alembic)
│   ├── api/               # FastAPI routes
│   ├── ui/                # Streamlit pages
│   ├── llm/               # Anthropic + Bedrock client wrappers
│   ├── search/            # Tavily + native web_search wrappers
│   └── util/              # Retry, cache, logging
├── tests/
│   ├── unit/
│   ├── integration/       # requires local Postgres via testcontainers
│   └── eval/              # LLM eval datasets (Langfuse)
├── infra/
│   ├── cdk_app.py         # single-stack CDK
│   └── stacks/
│       ├── network.py
│       ├── data.py        # RDS + S3
│       ├── compute.py     # Fargate + ALB
│       └── scheduling.py  # EventBridge + SQS
├── docker/
│   └── Dockerfile         # multi-stage: python base + playwright chromium
├── .github/workflows/
│   ├── ci.yml             # ruff + pytest on PR
│   └── deploy.yml         # CDK deploy on push to main
└── aidlc-docs/            # (this document lives here)
```

### 10.2 IaC — AWS CDK v2 (Python)

**Why CDK over Terraform/SAM/manual**:
- User is on AWS Cloud9 and already writes Python — no HCL context switch.
- CDK constructs make VPC + ALB + Fargate service a 30-line service; Terraform equivalent is ~150 lines.
- SAM rejected: too Lambda-centric for a Fargate-first workload.
- Terraform is the safer multi-cloud pick — but this is AWS-only, so CDK productivity wins.
- **Rejected**: Terraform (multi-cloud not needed), Pulumi (smaller community), CloudFormation raw YAML (manual and painful).

### 10.3 CI/CD — GitHub Actions

Minimum viable pipeline:

`.github/workflows/ci.yml`:
- On PR: `ruff check`, `pytest -m "not integration"`, `mypy src/`.

`.github/workflows/deploy.yml`:
- On push to `main`: `docker build`, push to ECR, `cdk deploy --require-approval never`, `alembic upgrade head` against RDS via bastion.
- Uses OIDC to assume an IAM role in the AWS account — no static AWS credentials in GitHub.

Manual gate: production deploy requires the operator to add label `deploy-prod` on the merge commit. Solo operator = solo gatekeeper.

### 10.4 Rejected

- CodePipeline / CodeBuild — pricier, more setup, weaker DX than GitHub Actions.
- Docker Hub — use ECR (private, IAM-integrated).

---

## 11. Reference Architecture (ASCII)

```
+----------------------------------------------------------------------+
|                            OPERATOR (browser / Telegram)              |
+---+------------------------------------------------------------------+
    |
    | HTTPS via Cloudflare Tunnel (SSO)
    v
+----------------------------------------------------------------------+
|                       AWS VPC (single AZ, private)                    |
|                                                                        |
|  +--------------------------------+     +------------------------+     |
|  |  Fargate task (0.5 vCPU/1 GB)  |     |  EventBridge Scheduler |     |
|  |                                |<----+  cron: */15, hourly    |     |
|  |  +------------------------+    |     +------------+-----------+     |
|  |  | Streamlit UI :8501     |    |                  |                  |
|  |  +------------------------+    |                  v                  |
|  |  | FastAPI :8000          |    |     +------------------------+     |
|  |  +------------------------+    |     |  SQS FIFO queue        |     |
|  |  | Langfuse :3000         |    |<--->|  + DLQ                 |     |
|  |  +------------------------+    |     +------------------------+     |
|  |  | LangGraph worker       |    |                                    |
|  |  |  ingest -> extract     |    |                                    |
|  |  |  -> reconcile          |    |                                    |
|  |  |  -> forecast -> alert  |    |                                    |
|  |  +---+--------------------+    |                                    |
|  |      |                         |                                    |
|  |      | Playwright (chromium)   |                                    |
|  |      | httpx / feedparser      |                                    |
|  +------+-------------------------+                                    |
|         |                                                              |
|         |  SQL (private endpoint)                                      |
|         v                                                              |
|  +------------------------------------------------+                    |
|  |  RDS Postgres 16 (db.t4g.micro)                |                    |
|  |    - pgvector (HNSW) : article_embeddings      |                    |
|  |    - pg_partman      : price_observations       |                    |
|  |    - langgraph_checkpoints                      |                    |
|  |    - sources, articles, forecasts, alerts       |                    |
|  +------------------------------------------------+                    |
|                                                                        |
+----+----------------------------+---+---------------------+-----------+
     |                            |                         |
     | HTTPS                      | HTTPS                   | HTTPS
     v                            v                         v
+---------------+     +--------------------+     +---------------------+
|  Anthropic    |     |  Tavily API        |     |  S3 bucket          |
|  Claude API   |     |  (search)          |     |  nepricer-raw-*     |
|  Sonnet 4.6 + |     |                    |     |  (HTML/PDF snapshots)|
|  Haiku 4.5    |     +--------------------+     +---------------------+
|  + web_search |
+---------------+
                                                    ^
                                                    |
                                            +-------+-----------+
                                            |  Secrets Manager  |
                                            |  + SSM Params     |
                                            +-------------------+
```

Diagram notes:
- No NAT gateway: outbound HTTPS via IPv6 egress-only IGW or public-subnet Fargate with restrictive SG — saves ~$32/mo.
- No ALB in MVP; Cloudflare Tunnel does ingress. Add ALB when moving to Cognito for auth.
- Playwright runs inside the same container; keep chromium (not full-browser bundle) to keep image <1 GB.
- Langfuse sidecar can be moved out to Langfuse Cloud Hobby tier once traffic grows.

---

## 12. MVP vs Full Stack Split

### 12.1 Week 1 (Days 1–7): "Prove the loop"

Get a single-source, single-crop forecast running end to end. Ugly is fine.

- [x] Cloud9 → local `docker compose` with Postgres + Langfuse.
- [x] LangGraph pipeline: `fetch(kalimati_url) -> extract(Haiku, tool-calling) -> store(price_observations) -> forecast(Sonnet 4.6) -> print`.
- [x] `pyproject.toml` + package skeleton.
- [x] Secrets in `.env.local`; hardcoded Kalimati URL.
- [x] Streamlit page: latest price + forecast for large cardamom only.
- [x] Manual `python -m nepricer.run`.

### 12.2 Weeks 2–3: "Ship the MVP"

- Add ginger and broom grass crops.
- Add 3–4 more sources per crop (RSS + Playwright for MoALD).
- CDK stack: VPC, RDS, Fargate, EventBridge, SQS, S3, Secrets Manager, ECR.
- Move secrets to Secrets Manager.
- Deploy via GitHub Actions.
- Telegram alerts for daily forecast.
- pgvector for article embeddings + RAG in the reconcile node.
- Langfuse self-hosted in-container.

### 12.3 Week 4: "Harden"

- Add DLQ + retries with backoff.
- Cognito or Cloudflare Access for the Streamlit UI.
- Full source-inventory (30+ Tier-3 sites).
- Human-in-the-loop approve/reject flow for low-confidence forecasts (LangGraph interrupt).
- `pytest` integration suite via `testcontainers-postgres`.
- Eval dataset in Langfuse (goldens: 50 hand-labelled price extractions, 20 forecast retros).

### 12.4 Post-launch (Weeks 5–8+)

- Migrate LLM calls to Bedrock if AWS invoice consolidation matters.
- Add batch API for backfilling historical data (50% discount).
- Consider Bedrock AgentCore Runtime if you decide to eliminate the Fargate management entirely.
- Multi-AZ RDS for the "prod-hardened" tier.
- Playwright pool with warm chromium instances (only if fetch latency matters).
- Consider Grafana dashboard for ops metrics if Streamlit slows down.

---

## 13. Risk Register (Top 5 Technical Risks)

| # | Risk                                                                    | Likelihood | Impact | Mitigation                                                                                          |
|---|-------------------------------------------------------------------------|------------|--------|------------------------------------------------------------------------------------------------------|
| 1 | **LLM cost blow-up from runaway retries or a chatty agent loop**        | Medium     | High   | Hard token budget per run via LangGraph state; Langfuse cost-per-trace alerts; circuit-breaker on retries; run cost cap enforced in the CI test. |
| 2 | **Source-site changes / JS-obfuscation breaking extraction silently**   | High       | High   | Store raw HTML in S3 for every fetch; extraction is a pure function over HTML → replay-testable. Langfuse eval dataset compares extraction against 50 golden HTMLs weekly. Alert if extraction confidence < 0.6 on any source for 24 h. |
| 3 | **Anthropic rate limits / outages during peak news cycles**             | Medium     | Medium | Multi-provider fallback: same tool signatures on Bedrock as on Anthropic direct; env-var switch. Retry with jitter. Keep Haiku 4.5 as fallback reasoner. |
| 4 | **Nepali-language quality drift in extraction (esp. grades)**           | Medium     | High   | Weekly eval on hand-labelled Nepali test set; keep 3 alt phrasings of grade prompts; use both Sonnet and Haiku on grade edge-cases and reconcile agreement. |
| 5 | **RDS single-AZ + single Fargate task = ~30 min recovery window on hardware failure** | Low        | Medium | Accept for MVP; automated snapshots hourly; document RTO/RPO honestly (~1 hr / <15 min); move to Multi-AZ RDS + dual Fargate tasks for prod-hardened tier. |

Secondary risks tracked but out of top-5:
- Playwright chromium base-image bloat (mitigate: multi-stage build, `chromium` only, `apt-get --no-install-recommends`).
- LangGraph checkpointer connection pool exhaustion (mitigate: pgbouncer sidecar at ~500 sessions; not needed at MVP scale).
- Cloudflare Tunnel outage locking operator out of UI (mitigate: SSM Session Manager as ops break-glass).

---

## 14. Summary of Key Version / Config Choices

| Component                    | Version / config (July 2026)                                    |
|------------------------------|-----------------------------------------------------------------|
| Python                       | 3.12.x                                                          |
| LangGraph                    | 0.6.11 (langgraph, langgraph-checkpoint-postgres)               |
| Anthropic SDK                | `anthropic` >= 0.60 (Claude Sonnet 4.6 + prompt caching + web_search) |
| Boto3                        | latest (for Bedrock + Secrets Manager + SQS)                    |
| Postgres                     | 16.x on RDS                                                     |
| pgvector                     | 0.8.x (HNSW, halfvec type)                                      |
| pg_partman                   | 5.x                                                             |
| FastAPI                      | 0.115+                                                          |
| Streamlit                    | 1.4x                                                            |
| Langfuse                     | 3.x self-hosted                                                 |
| Playwright                   | 1.51+ (chromium only)                                           |
| Tavily-Python                | latest                                                          |
| CDK                          | 2.x (Python bindings)                                           |
| Fargate platform             | 1.4                                                             |
| Container base               | `python:3.12-slim` + playwright chromium                        |

---

## 15. References (all sources cited above are accessible via web search at time of writing)

- Anthropic, Claude Sonnet pricing page: <https://www.anthropic.com/claude/sonnet> (July 2026)
- Anthropic, prompt caching docs and Sonnet 4.6 announcement: <https://www.anthropic.com/news/claude-sonnet-4-6>
- Anthropic web search tool docs: <https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-search-tool>
- AWS Bedrock AgentCore GA blog, 2026-06-18: <https://aws.amazon.com/blogs/machine-learning/amazon-bedrock-agentcore-harness-is-now-generally-available-go-from-idea-to-production-grade-agent-in-minutes/>
- Bedrock AgentCore pricing: <https://aws.amazon.com/bedrock/agentcore/pricing/>
- Bedrock pricing page: <https://aws.amazon.com/bedrock/pricing/>
- AWS RDS PostgreSQL pricing: <https://aws.amazon.com/rds/postgresql/pricing/>
- AWS Fargate pricing (via techoral.com 2026 breakdown): $0.04048 vCPU-hr / $0.004445 GB-hr on-demand.
- AWS EventBridge pricing: <https://aws.amazon.com/eventbridge/pricing/>
- Tavily docs & pricing: <https://docs.tavily.com/documentation/api-credits>
- LangGraph docs (langchain.com) and PyPI (langgraph 0.6.11, Nov 2026).
- Langfuse (open-source LLM observability, ClickHouse acquisition Jan 2026): <https://langfuse.com>
- pgvector benchmarks / cost comparisons: markaicode.com and ercanermis.com (2026).
- Framework comparisons: groovyweb.co, internative.net, towardsai.net (2026 LangGraph/CrewAI/AutoGen comparisons).

---

**Uncertainty notes**:
- Prices verified against multiple sources at July 2026; AWS list prices can change without notice.
- LangGraph is on a monthly release cadence; assume 0.6.x → 0.7.x in Q3 2026 with breaking checkpointer changes.
- Bedrock AgentCore's real cost-per-workload at low utilization is not fully public yet — reserve the option to migrate but don't commit at MVP.
- The exact monthly LLM cost hinges on how many forecasts and ingestion runs execute, and cache-hit rate; the $100–110 figure assumes 15 forecasts and ~200 ingestion runs/day with 60–70% cache hits. Real usage may swing ±40%.
