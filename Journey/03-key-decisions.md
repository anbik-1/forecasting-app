# 03 — Key Decisions

These are the five choices that most affect what the system does and how much it costs. Every other design decision follows from these.

Format for each: **What was decided → Why → What was rejected → Reversibility**.

---

## Decision 1: Realistic accuracy target of 58–68% directional (not 95%)

**Decided:** The system publishes directional forecasts (up / down / stable) with a magnitude band (slight / moderate / sharp) — never a point-precise price. Target hit-rates by commodity/horizon are documented in `02-inception-phase-summary.md` and locked in `aidlc-docs/inception/research/04-forecasting-methodology.md` §10 and `requirements.md` §10.

**Why:**
- No forecaster on Earth achieves 95% directional accuracy on any commodity — see `01-project-genesis.md` for the comparison table.
- Nepal cash crops are structurally harder than any comparable benchmark (thinner data, more informal trade, more regime shifts, single-buyer dependence on India).
- 60% directional hit-rate with good position sizing is *hugely profitable*. You don't need 95%.
- Overclaiming accuracy is the fastest way to destroy trust in the system the first time it's visibly wrong.

**Rejected alternatives:**
- **Point-precise price forecasts** (e.g. "Rs 2,430/kg next Friday"). Rejected: false precision, undermines credibility, no scientific basis for that claim on this market.
- **95% claim you originally asked for.** Rejected: not achievable; anyone claiming it either doesn't understand the market or is misleading you.
- **"Trust me it works" with no backtest.** Rejected: you need a backtest against known historical shocks before deploying capital. That's Unit 7.

**Reversibility:** Low. This decision cascades into UI design (no ticker of precise prices), agent prompts (must forbid fake precision), and how the system is marketed to future users. Changing it later means substantial rework.

---

## Decision 2: Grade taxonomy = Bold / Jumbo Jet / Ordinary (dropping "SD")

**Decided:** The three canonical Nepal-side cardamom grades are **Bold**, **Jumbo Jet**, and **Ordinary**. India-side grades (Badadana, Chotadana) also tracked separately for Sikkim/Siliguri prices. Every price fact stores an explicit `grade` field with `"unspecified"` as a valid value (not null).

**Why:**
- Track 1 research verified FLCEN (Federation of Large Cardamom Entrepreneurs Nepal) December 2025 price quotes. These three grades appear. "SD" (Super Deluxe) does not appear in any primary source.
- "AGEB / super-bold" in your original spec are actually Kerala **green cardamom** (*Elettaria cardamomum*) grades — a completely different species from Nepal's **large/black cardamom** (*Amomum subulatum*). Conflating them would break every forecast.
- The Extraction Agent has a hard-coded disambiguation rule enforced by unit tests (FR-EXT-2).

**Rejected alternatives:**
- **Keep "SD" as a grade.** Rejected: no primary source uses it. If you have a source that does, tell me and I'll add it back.
- **Ignore grade, use one price per commodity.** Rejected: same-day price spread between top and bottom cardamom grades is ~10%. Averaging destroys the arbitrage signal.
- **Use export-market grades (Super Bold, AGEB, AGB, AGS).** Rejected: those are for green cardamom moved into Gulf markets. Nepal's product doesn't get graded that way domestically.

**Reversibility:** Medium. Grade is a database column with a check constraint; adding a new grade requires a migration + update to extraction prompts. Removing a grade with historical data would be lossy.

---

## Decision 3: Publish 1-week + 2-week directional only; Amriso monthly

**Decided:**
- Cardamom and Ginger: 1-week and 2-week directional forecasts with confidence + evidence.
- 3-month: **narrative outlook only** (paragraph of reasoning), never a directional call.
- Daily: **not published** (too noisy, no signal at that resolution).
- Amriso: **monthly seasonal outlook only** (no daily/weekly source exists anywhere in the world for this commodity).

**Why:**
- Track 4 research: forecasting literature is unanimous that daily commodity forecasts on thin markets are indistinguishable from noise.
- Amriso: verified during Track 2 (data sources) that no daily/weekly price feed exists — not Kalimati, not Agmarknet, not Nepal Customs, not any aggregator. Only monthly production estimates and quarterly export data. A weekly forecast would be pure hallucination.
- Cardamom + ginger have enough India-side daily data (Spices Board, Agmarknet arrivals) to support weekly and biweekly signals; not much more.

**Rejected alternatives:**
- **Daily forecasts across all commodities.** Rejected: false precision on 5 of 6 (commodity × grade) combinations; the daily view would be dishonest.
- **Add a 3-day tactical horizon.** Considered. Rejected for MVP because it adds UI complexity without a validated signal source. Might revisit post-MVP if the 2-week model backtests strongly and users demand something shorter.
- **Amriso weekly.** Rejected: would require fabricating data. If you want weekly Amriso we need to first partner with a broom co-op or trader for a weekly manual submission — that's a real project, not something the agent can generate.

**Reversibility:** High. Adding a new horizon is a code change plus a backtest. If the 2-week hit-rate is strong we can layer in daily post-MVP; if it's weak, the daily was always going to be worse.

---

## Decision 4: LangGraph self-hosted on Fargate (not Bedrock AgentCore) at MVP

**Decided:** Agent orchestration runs as a Python LangGraph 0.6.11 application in a single AWS Fargate task at MVP. Migration to Bedrock AgentCore is on the roadmap for Month 3+ once we have production traffic patterns to inform the migration.

**Why:**
- ~30% cheaper for the MVP traffic profile (a handful of scheduled runs per day, not high-QPS).
- LangGraph has more mature primitives *right now* (2026 mid-year) for the state-machine patterns we need: durable checkpoints, human-in-the-loop pauses, replay from checkpoint.
- Bedrock AgentCore locks you into AWS and its abstractions; LangGraph keeps LLM-provider portability (if Anthropic pricing changes drastically, we can swap to Bedrock Claude, OpenAI, or self-hosted Llama with mostly config changes).
- Local dev experience is faster (docker-compose + a Python process).

**Rejected alternatives:**
- **Bedrock AgentCore from day 1.** Rejected for MVP; considered again at scale. Cost 30% higher for MVP volume; less mature orchestration primitives; but eliminates container-management burden — an appealing tradeoff at scale.
- **CrewAI or AutoGen.** Rejected: role-based conversation model doesn't fit the deterministic scheduled-pipeline pattern we need. LangGraph's state machines are a better structural fit.
- **Bespoke Python asyncio with Claude SDK.** Rejected: you lose observability, checkpointing, and human-in-the-loop features that LangGraph provides out of the box. Reinventing them costs more than the framework does.
- **Airflow or Prefect for LLM workflow orchestration.** Rejected: they're better for classical ETL; LLM orchestration has different concerns (streaming, tool-calling, retries with prompt refinement).

**Reversibility:** Medium. LangGraph → AgentCore migration is planned; the abstraction between agent logic and the orchestration framework is clean enough that it's tractable. Direction of migration is one-way easy (self-hosted → managed); reverse is painful.

---

## Decision 5: Anthropic direct API (not Bedrock) with Bedrock as fallback

**Decided:** Claude Sonnet 4.6 calls go directly to `api.anthropic.com` at MVP. Bedrock Claude adopted as environment-variable-swap fallback for the availability NFR (NFR-AVAIL-3).

**Why:**
- Feature parity: new Anthropic capabilities (prompt caching, extended thinking, computer use, etc.) land on the direct API 2–4 weeks before Bedrock.
- Prompt caching is *especially* important for us — the Extraction Agent processes similar article structures repeatedly; prompt cache hits reduce cost by 40–60% on cached prefix.
- Per-token pricing is identical between Anthropic direct and Bedrock (as of 2026 pricing).
- Bedrock is worth adopting for compliance/enterprise reasons that don't apply to a solo operator side-project.
- Fallback pattern: LLM client is a factory that reads `ANTHROPIC_PROVIDER=direct|bedrock` env var. Swapping is one config change.

**Rejected alternatives:**
- **Bedrock-only.** Rejected for the feature-lag reason. Prompt-caching maturity gap alone justifies direct API for MVP.
- **OpenAI as primary.** Rejected: Sonnet 4.6 outperforms GPT-4o on structured extraction with domain-specific disambiguation rules in our informal testing (documented in research/03). Also, prompt-caching pricing is more favourable on Anthropic.
- **Self-hosted open model (Llama 3.x, Qwen).** Rejected for MVP: extraction/disambiguation quality on Nepali-language mixed with English commodity terms is materially worse; would need heavy fine-tuning. Revisit post-MVP if per-forecast cost becomes a constraint.

**Reversibility:** High. It's literally an env var + a factory in `shared/llm_client.py`. If Anthropic goes down for a day, we flip to Bedrock. If Anthropic pricing balloons, we flip to Bedrock or evaluate alternatives.

---

## Decisions consciously deferred to Construction phase

These aren't decided yet — they'll be pinned down during per-unit Functional Design in Construction phase. They're documented explicitly so we don't accidentally lock them in the wrong way.

1. **Exact wording of Extraction Agent system prompt.** Application Design specifies structural requirements (disambiguation, grade normalization, no fabrication, JSON schema); final prompt tuning during U4 Functional Design.
2. **Exact confidence-score formula weights.** Methodology research proposes a heuristic (source tier + fact freshness + corroboration count + conflict presence); final coefficients calibrated during U6 build after backtest results.
3. **Kathmandu Post URL regex patterns.** Depends on their current site structure at build time; done during U3 Ingestion.
4. **Event calendar seed content for 2026-2027.** Structural design done; actual calendar entries populated in U2 seed data + U6 first backtest.
5. **Human review UX flow.** Application Design specifies the endpoints and states; final visual/interaction design during U8 Dashboard.

If any of these feel like they should be locked earlier, tell me and we'll pull them forward into a formal decision doc.

---

*Next: `04-current-state.md` — what actually exists on disk right now.*
