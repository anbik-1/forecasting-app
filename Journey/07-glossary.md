# 07 — Glossary

Every term used across Journey and aidlc-docs, in plain English. Alphabetical.

## Commodities

**Alaichi** — Nepali name for **Large Cardamom**. *Amomum subulatum*. Black/large capsules. Nepal's crop.

**Amriso** (also **Kucho**, **Amliso**) — Nepali name for **Broom Grass**. Panicles used for making brooms. Grown in eastern hills.

**Aduwa** — Nepali name for **Ginger** (*Zingiber officinale*).

**Amomum subulatum** — scientific name for Large/Black Cardamom (Nepal's crop). Distinct from Elettaria cardamomum.

**Elettaria cardamomum** — scientific name for Small/Green Cardamom (Kerala, Guatemala). NOT what we forecast. The Extraction Agent has a mandatory rule to distinguish these.

## Cardamom Grades

**Bold** — Top Nepal-side grade. Largest, ripest, best-quality capsules. Commands the highest price.

**Jumbo Jet (JJ)** — Second-tier Nepal-side grade. Large capsules, low moisture (<12%), tail-cut.

**Ordinary (also Chalan Chalti)** — Third-tier Nepal-side grade. Average/usual quality.

**Badadana** — India-side (Sikkim, Siliguri) grade meaning "large-grain" cardamom. Reported daily by Spices Board India.

**Chotadana** — India-side grade meaning "small-grain" cardamom. Also reported daily by Spices Board India.

**AGEB / AGB / AGS / Super-Bold** — Kerala green cardamom grades. **NOT applicable to Nepal's crop**. If a source uses these terms and mentions cardamom, that source is talking about green cardamom, not our commodity.

## Ginger Forms

**Fresh (Kacho Aduwa)** — rhizome sold undried. ~75% of Nepal export volume. More perishable, more volatile prices.

**Dried (Sutho)** — dried ginger. ~25% of Nepal export. Less perishable, more stable prices, more Ayurveda/pharma demand.

## Markets & Locations

**Agmarknet** — India Ministry of Agriculture unified mandi price platform. Daily wholesale min/max/modal prices + arrival quantities for 3,000+ Indian mandis. Our best ginger data source. API via data.gov.in.

**Birtamod** — physical price-discovery hub in eastern Nepal for cross-border trade.

**Dharan** — physical price-discovery hub in Nepal.

**e-NAM** — India's other unified agri-market platform. Overlaps with Agmarknet.

**Gaighat** — Nepal price hub.

**Gangtok** — Sikkim capital; Spices Board reports daily cardamom prices here.

**Hojai** — Assam mandi; Agmarknet-covered; near-border proxy for Nepal ginger.

**Jogbani** — Bihar border checkpoint; Nepal-India ginger trade route.

**Kakarbhitta / Kakarvitta** — Nepal eastern border checkpoint (with Panitanki in India). Highest-volume cardamom + ginger checkpoint.

**Kalimati** — Kathmandu Fruit & Vegetable Wholesale Market. Regulated by government. Best Kathmandu-side ginger price proxy.

**Panitanki** — West Bengal border checkpoint opposite Kakarbhitta.

**Siliguri** — West Bengal city; major cardamom trade hub; Spices Board daily price point; Nepali cardamom transits through here.

**Singtam** — Sikkim; Spices Board daily cardamom price point.

## Organizations

**DGFT** — India's Directorate General of Foreign Trade. Publishes the restricted-item list that historically has been used to throttle Nepali imports.

**FLCEN** — Federation of Large Cardamom Entrepreneurs of Nepal. Publishes grade-wise price quotes cited by Nepali press.

**FNCCI** — Federation of Nepalese Chambers of Commerce and Industry.

**ICIMOD** — International Centre for Integrated Mountain Development. Kathmandu-based research org.

**MoALD** — Nepal Ministry of Agriculture & Livestock Development.

**Nepal Rastra Bank** — Nepal's central bank. Publishes NPR/INR forex data.

**Spices Board India** — Indian government agency. Publishes daily large cardamom prices by grade by market on indianspices.com.

**TEPC** — Trade & Export Promotion Centre (Nepal). Publishes commodity profiles.

## Forecasting Terms

**Actionable** — a forecast state indicating it has passed human review and can inform trading decisions. A forecast starts as `human_reviewed=false` (draft) and becomes actionable only after review.

**Backtest** — replaying the system against historical data (with point-in-time discipline) to score how well it would have called known past events.

**Confidence** — a heuristic score attached to every forecast reflecting how much we trust it. Function of source tier, fact freshness, corroboration count, and conflict presence.

**Directional forecast** — a call of `up`, `down`, or `stable` (as opposed to a point-precise price). What we publish.

**Evidence chain** — the list of `fact_ids` the forecast agent consumed to produce a given forecast. Every forecast has one. Enables full auditability.

**Event Calendar** — first-class table storing recurring events (harvests, festivals) and ad-hoc events (border closures, DGFT notices) that the forecasting agent consumes as structural signals.

**Grade** — the quality tier of a commodity (see cardamom grades above). Every price fact stores this. Forecasts are produced per commodity per grade.

**Hit rate / Directional hit rate** — the % of forecasts where the direction (up/down/stable) matched the actual price movement over the forecast horizon.

**Horizon** — the forward time window a forecast covers. We publish 1-week and 2-week horizons.

**Layer A / Layer B / Layer C** — the three layers of our forecasting ensemble:
- Layer A: deterministic structural rules
- Layer B: LLM reasoning
- Layer C: time-series naive baseline
Full disagreement between layers triggers a caution flag.

**Magnitude band** — the strength label attached to a directional forecast: `slight`, `moderate`, or `sharp`. Never a specific percentage — that would be false precision.

**Point-in-time discipline** — the requirement that when replaying a backtest against a past event, the agent only sees facts that were available BEFORE the event. Enforced by filtering the fact store on `fetch_date`.

**Staleness flag** — a boolean attached to a forecast indicating a key Tier-1 input signal is older than a threshold (7 days for cardamom/ginger, longer for amriso). Stale forecasts still publish but with a visible warning.

**Structural pattern** — the coded knowledge in Layer A: e.g., "quarantine restriction on Nepali ginger → 20-40% price crash within 2-4 weeks".

## System Components / Units

**Extraction Agent (U4)** — LangGraph node using Sonnet 4.6 to turn raw article/HTML text into structured `price_facts` records with grade normalization, disambiguation guardrails, and no-fabrication rules.

**Fact Store** — the `price_facts` Postgres table + associated metadata tables. Dated, sourced, graded, tiered, confidence-scored.

**Forecasting Agent (U6)** — the 3-layer hybrid model that produces directional forecasts + evidence chains.

**Human Review Gate** — the workflow state that gates a forecast from "draft" to "actionable" pending human sign-off.

**Ingestion Agent (U3)** — the scheduled fetchers that pull from Spices Board, Agmarknet, Kalimati-rate, Kathmandu Post RSS, etc. Rate-limit polite, retries with backoff, dead-letter for failures.

**Reconciliation Agent (U5)** — scheduled job that finds materially-conflicting facts about the same commodity/grade/timeframe and writes to the `conflicts` table with reasoning. Never silently overwrites.

**Source Registry** — the `sources_registry` table listing every ingested source with tier, poll frequency, commodity relevance, current health.

## Tech Stack Terms

**Alembic** — Python database migration tool for Postgres. Manages schema versions.

**Anthropic direct API** — calling Claude via api.anthropic.com (as opposed to via AWS Bedrock).

**Bedrock / Bedrock AgentCore** — AWS managed service for LLM inference and agent orchestration. Our fallback (env var swap), not primary.

**CDK** — AWS Cloud Development Kit. Infrastructure-as-code in Python. Used for U1 Infra.

**Fargate** — AWS serverless container runtime. Where our worker + API run.

**LangGraph** — Python state-machine framework for LLM agent orchestration. Version 0.6.11 pinned. Where our extraction/reconciliation/forecasting agents live.

**Langfuse** — open-source LLM observability platform. Tracks every LLM call with cost, latency, prompt, response.

**pgvector** — Postgres extension for vector similarity search. Used for RAG over ingested articles.

**RDS** — AWS Relational Database Service. Where Postgres lives.

**Sonnet 4.6** — Claude Sonnet 4.6 model. Our extraction + reconciliation + forecasting LLM.

**TimescaleDB** — Postgres extension for time-series. Considered but NOT adopted at MVP (plain partitioning sufficient).

## AI-DLC Workflow Terms

**AI-DLC** — AI-Driven Development Life Cycle. The methodology this scaffold enforces. Three phases: Inception, Construction, Operations.

**Construction Phase** — the phase where actual code gets written. Currently NOT STARTED.

**FR** — Functional Requirement. Numbered as FR-<category>-<n> in requirements.md.

**Greenfield / Brownfield** — greenfield = no existing code (our situation). Brownfield = existing code that must be reverse-engineered first.

**Inception Phase** — the phase where requirements + design happen. Currently COMPLETE.

**NFR** — Non-Functional Requirement. Performance, cost, availability, security, etc. Numbered NFR-<category>-<n>.

**Unit** — a buildable module of the system, e.g. U3 = Ingestion Agent. See `04-current-state.md` for the full list.

**Unit Loop** — Construction-phase pattern: for each Unit, run Functional Design → NFR Requirements → NFR Design → Infrastructure Design → Code Generation, with approval gates.

---

If a term you see anywhere isn't here, tell me and I'll add it.

---

*End of Journey folder. Loop back to `00-README.md` for the index.*
