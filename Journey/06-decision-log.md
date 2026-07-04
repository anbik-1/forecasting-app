# 06 — Decision Log

Running paper trail of every non-trivial decision, in chronological order.

Format: `[timestamp] DECISION-XX: <one-line summary>` followed by rationale + reversibility.

---

## D-01: Accept 58–68% directional accuracy target instead of user's 95% claim
**Timestamp:** 2026-07-03T21:01:37Z (initial pushback), implicit approval 2026-07-04T05:17:58Z ("continue with your work")
**Rationale:** 95% is not achievable on any commodity by any forecaster. Nepal cash crops are structurally harder than the hardest benchmark case. See `03-key-decisions.md` §1 and `aidlc-docs/inception/research/04-forecasting-methodology.md` §10.
**Reversibility:** Low. Cascades into UX, agent prompts, positioning.
**Status:** Locked pending explicit user pushback.

---

## D-02: Grade taxonomy = Bold / Jumbo Jet / Ordinary (drop "SD")
**Timestamp:** 2026-07-03T21:23:00Z (research findings), implicit approval 2026-07-04T05:17:58Z
**Rationale:** FLCEN Dec 2025 quotes verify Bold/Jumbo Jet/Ordinary; no primary source uses "SD". Also caught species-confusion in user spec ("AGEB / super-bold" are Kerala green cardamom, not Nepal's large/black).
**Reversibility:** Medium. Grade is a DB column; can add "SD" back with a migration if user provides a source.
**Status:** Locked pending explicit user pushback.

---

## D-03: Publish 1w + 2w directional only; Amriso monthly-only
**Timestamp:** 2026-07-03T21:23:00Z, implicit approval 2026-07-04T05:17:58Z
**Rationale:** Daily forecasts on thin commodity markets are noise. Amriso has no daily/weekly source anywhere — a weekly forecast would be fabrication.
**Reversibility:** High. Add a horizon later once 2w hit-rate is validated.
**Status:** Locked pending explicit user pushback.

---

## D-04: LangGraph 0.6.11 self-hosted on Fargate for MVP (not Bedrock AgentCore)
**Timestamp:** 2026-07-03T21:23:00Z, implicit approval 2026-07-04T05:17:58Z
**Rationale:** 30% cheaper for MVP volume; more mature primitives; LLM-provider portable; better local-dev. AgentCore migration deferred to Month 3+.
**Reversibility:** Medium. Migration to AgentCore planned; direction is one-way easy.
**Status:** Locked pending explicit user pushback.

---

## D-05: Anthropic direct API for LLM calls (not Bedrock) with Bedrock as fallback
**Timestamp:** 2026-07-03T21:23:00Z, implicit approval 2026-07-04T05:17:58Z
**Rationale:** Feature parity 2-4 weeks earlier on direct API; prompt caching maturity; same per-token pricing. Env-var-swap fallback pattern.
**Reversibility:** High. Config change.
**Status:** Locked pending explicit user pushback.

---

## D-06: 9-unit decomposition (U1 Infra, U2 Schema, U3 Ingestion, U4 Extraction, U5 Reconciliation, U6 Forecasting, U7 Backtest, U8 Dashboard, U9 Alerting)
**Timestamp:** 2026-07-04T05:43:00Z (Units Generation completion)
**Rationale:** 100% FR/NFR coverage; considered and rejected 4 split/merge candidates in `units.md` §2.0. Sprint 1 unblocks with U1 + U2 in parallel.
**Reversibility:** Medium. Splitting/merging units later is doable but touches multiple stages.
**Status:** Locked.

---

## D-07: Timeline = 8 weeks (not user's original 4-week claim)
**Timestamp:** 2026-07-04T05:43:00Z (Workflow Planning completion)
**Rationale:** Honest per-unit effort estimation in `workflow-plan.md` §4. Original 4 weeks was aspirational for a solo operator with per-unit ceremony.
**Reversibility:** Depends on execution model. Option C (MVP-first) potentially delivers a working artifact within Session 1, though full 9-unit build still spans multiple sessions.
**Status:** Locked as the AI-DLC-ceremonial timeline. Actual delivery may be faster or slower depending on construction option (see file 05).

---

## D-08: Repository monorepo layout at himalayan-arb/
**Timestamp:** 2026-07-04T05:43:00Z (Units Generation)
**Rationale:** Solo-operator maintainability. Structure: `backend/ worker/ frontend/ infra/ shared/ migrations/ tests/ scripts/`. `shared/` rationale documented in `units.md` §3.
**Reversibility:** Medium. Structure changes require rewriting import paths.
**Status:** Locked.

---

## D-09: Create Journey/ folder for human-readable decision narrative
**Timestamp:** 2026-07-04T06:25:32Z
**Rationale:** User explicitly requested a review-able narrative separate from the formal aidlc-docs specification stack.
**Reversibility:** N/A — additive documentation.
**Status:** Complete.

---

## Pending decisions (require your input)

### D-10 (pending): Which Construction option (A/B/C/D)?
**Options laid out in:** `05-whats-next.md`
**My recommendation:** Option C (MVP-first vertical slice)
**Blocking on:** User choice

### D-11 (pending): Confirm project codename `himalayan-arb`
**Alternatives you might prefer:** `alaichi-signals`, `nepal-arb`, `hillcrop-oracle`, or anything else
**Blocking on:** User choice, though defaults to `himalayan-arb` if silent

### D-12 (pending): Agmarknet API key registration
**Note:** Ingestion of Agmarknet ginger data requires a free API key from data.gov.in. Registration is on the user; the code will read the key from Secrets Manager.
**Blocking on:** User to register at data.gov.in when we reach U3 (Ingestion). Not blocking for MVP-Zero if we start with Spices Board (which is HTML-scraped, no key needed).

### D-13 (pending): Anthropic API key
**Note:** Extraction and Forecasting agents (U4, U6) need an Anthropic API key. MVP-Zero can start without one (uses hard-coded parser + rules-only forecast).
**Blocking on:** User to provide when we reach U4. Not blocking for MVP-Zero.

### D-14 (pending): AWS deployment target
**Note:** U1 (Infra) deploys to AWS. Which account, which region? Cloud9 shows `us-east-1` by default.
**Blocking on:** User to confirm before U1 code generation. Not blocking for MVP-Zero (local docker only).

---

## How this log is maintained

Every time a non-trivial decision is made or a pending decision is resolved:
1. Append a new `D-NN` entry with timestamp, rationale, reversibility, status
2. Never delete or edit old entries — if a decision is reversed, add a new entry that supersedes it (e.g. "D-XX supersedes D-04")
3. Cross-reference to the relevant file in `03-key-decisions.md` or `aidlc-docs/` where fuller context lives

This log is the fastest way to answer "why did we do X?" months later.

---

*Next: `07-glossary.md` — terms explained for future-you.*
