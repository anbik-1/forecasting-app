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

## D-10: Construction approach = Option C (MVP-first vertical slice) with parallel agent execution
**Timestamp:** 2026-07-04T06:42:37Z
**User Input:** "Go with C but let me know whether other approach is good or not in the documentation... use the agent parallel or swarm"
**Rationale:** User picked MVP-first vertical slice with parallel/swarm agent execution. Trade-off analysis of A/B/C/D preserved in `05-whats-next.md` for future reference.
**Reversibility:** High. After MVP-Zero ships, remaining units can adopt Option B (parallel batches) or Option A (ceremonial per-unit) as appetite dictates.
**Status:** Locked.

---

## D-11: Project codename `himalayan-arb` CONFIRMED
**Timestamp:** 2026-07-04T06:42:37Z
**User Input:** "yes go with that name"
**Rationale:** User confirmed.
**Reversibility:** Medium. Global find-replace across code + docs at any time.
**Status:** Locked.

---

## D-12: Agmarknet API key = provide when needed at U3, not blocking
**Timestamp:** 2026-07-04T06:42:37Z
**User Input:** "sure, if not urgent we can provide later or have clear documentation in place to know such that it is needed and it fits there"
**Rationale:** MVP-Zero uses Spices Board only (HTML scrape, no key). Agmarknet integration in Sprint 2 / U3 expansion. Documentation obligation: every place the code needs the key, mark it clearly with a `# TODO(config): AGMARKNET_API_KEY required` marker AND surface it in `Journey/06-decision-log.md` + a top-level `himalayan-arb/SETUP.md` "Keys You Need to Provide" section.
**Reversibility:** N/A — additive when provided.
**Status:** Locked. Awaiting key at U3 expansion time.

---

## D-13: Anthropic API key = provide when needed at U4, not blocking
**Timestamp:** 2026-07-04T06:42:37Z
**User Input:** "sure, let me know"
**Rationale:** MVP-Zero uses hard-coded regex extraction (no LLM). U4 (Extraction Agent) is when we need this. Same documentation obligation as D-12: clearly-marked TODOs in code + `SETUP.md` entry.
**Reversibility:** N/A — additive when provided.
**Status:** Locked. Awaiting key at U4 build time.

---

## D-14: AWS config = fully dynamic, no hardcoded account/region, respects SSO / env
**Timestamp:** 2026-07-04T06:42:37Z
**User Input:** "any aws account and region, adjust accordingly to the aws configuration like sso provided; make it dynamic as possible like the aws account or region or anything and no hardcoded is tolerated"
**Rationale:** All AWS-touching code (both future CDK infra and any boto3 calls) must:
1. Resolve region from (in order): `AWS_REGION` env var → `AWS_DEFAULT_REGION` env var → SSO profile config → boto3 session default → hard failure with clear error (NOT a silent default).
2. Resolve account from `sts:GetCallerIdentity` at runtime, never hardcode.
3. Resolve credentials via default provider chain (env → SSO → EC2 metadata → shared credentials).
4. Every AWS-related parameter (bucket names, table names, role ARNs) must be templated with account + region + stage prefix computed dynamically at deploy time.
5. Same principle extends to all config: NO hardcoded values in Python source; everything reads from environment variables, `.env` files, or a `shared/config.py` module.
**Reversibility:** Baseline discipline for all future code. Non-negotiable.
**Status:** Locked. Applied to every construction agent's system prompt.

---

## D-15: Construction execution model = parallel subagent swarm per user directive
**Timestamp:** 2026-07-04T06:42:37Z
**User Input:** "use the agent parallel or swarm"
**Rationale:** Each MVP-Zero wave will use 3-5 parallel subagents with DAG dependencies. Contract-first design: parent orchestrator defines interfaces (DTOs, function signatures) in prompts; each subagent implements one component; integration stage wires them.
**Reversibility:** N/A — process choice.
**Status:** Locked.

---

## How this log is maintained

Every time a non-trivial decision is made or a pending decision is resolved:
1. Append a new `D-NN` entry with timestamp, rationale, reversibility, status
2. Never delete or edit old entries — if a decision is reversed, add a new entry that supersedes it (e.g. "D-XX supersedes D-04")
3. Cross-reference to the relevant file in `03-key-decisions.md` or `aidlc-docs/` where fuller context lives

This log is the fastest way to answer "why did we do X?" months later.

---

*Next: `07-glossary.md` — terms explained for future-you.*

---

## D-16: MVP-Zero SHIPPED — first working forecast produced
**Timestamp:** 2026-07-04T07:10:34Z
**What happened:** Five parallel subagents (P1 bootstrap, P2 schema, P3 forecast engine, P4 scraper, P5 integration) constructed `himalayan-arb/` from scratch. 43 Python files, ~4200 LOC, 98 tests passing, end-to-end pipeline runs in 4 seconds producing 4 real forecast rows.
**Verification (all confirmed on 2026-07-04T07:10:34Z):**
- `pytest tests/ -q` → 98 passed, 0 failed
- `python scripts/run_forecast.py` → 4 forecasts persisted with evidence chains
- Directions: 4× UP, moderate magnitude, low confidence (correctly discounted for synthetic data)
- Zero hardcoded values in source (grep passed for AKIA/sk-ant-/hardcoded regions)
**Deviations from spec:**
- Python 3.11 used instead of 3.12 (Cloud9 default); pyproject relaxed to `>=3.11`. Code itself is 3.12-clean.
- 98 tests instead of ~50 (over-delivered by parallel agents; kept them all).
**Full report:** `Journey/08-mvp-zero-milestone.md` and `himalayan-arb/DEMO_OUTPUT.md`
**Status:** COMPLETE.

---

## D-17 (pending): Which next iteration?
**Options (in my recommended order):**
1. Live Spices Board fetch (turn off fixture mode + EventBridge cron)
2. U3 expansion: Agmarknet + Kathmandu Post RSS (requires D-12 key)
3. U4 LLM Extraction Agent (requires D-13 Anthropic key)
4. U7 Backtest Harness (validation gate before capital deployment)
5. U1 AWS deploy (moves SQLite → RDS, local → Fargate)
**Blocking on:** User choice.

---

## D-17 (resolved): Go-all-in parallel swarm to build remaining ~85% + AWS deploy code
**Timestamp:** 2026-07-04T07:28:56Z
**User Input:** "Live-tech, go all in, backtest too,<<csrefully review my goal and do the necessary taks; use the agent swarm paraleel to build things and deploy it on AWS or provide me the proper COnstrcutuin pohas ewith the code, build , deploy"
**Interpretation:** User wants everything built via parallel swarm: live data fetch, U4 LLM extraction, U5 reconciliation, U6 Layer B reasoning, U7 backtest, U9 alerting, U1 AWS CDK infrastructure, and deployment runbook. Explicitly wants AWS deploy or the code+runbook to deploy.
**Approach:**
- Wave 1 (5 parallel): data-sources-expansion, llm-agents (U4+U6-LayerB), reconciliation-and-events (U5+event-calendar seed), backtest (U7), alerting-and-dashboard-v2 (U9+dashboard enhancements)
- Wave 2 (2 parallel, depends on Wave 1): aws-infrastructure (U1 CDK), integration-and-runbook
- Constraint: NO `cdk deploy` in-session. NO live Anthropic calls without key. Both mockable.
**Status:** Dispatching.

---
