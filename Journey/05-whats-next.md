# 05 — What's Next

Four options for how to run the Construction phase. Pick one and reply. My recommendation is Option C — reasoning at the bottom.

---

## Option A — Full ceremonial per-unit construction (faithful AI-DLC)

**What happens:** For each of the 9 units, in order (U1 → U2 → ... → U9), I run the mandatory 5 stages:
1. Functional Design → you approve
2. NFR Requirements → you approve
3. NFR Design → you approve
4. Infrastructure Design → you approve
5. Code Generation → you approve

Then Build & Test at the end.

**Approval gates:** ~45 (5 per unit × 9 units).

**Time:** Realistically 6–10 sessions of interactive work with you, plus my running time. Calendar-wise, the 8-sprint plan.

**Pros:**
- Faithful to the AI-DLC methodology the scaffold enforces
- Every micro-decision is auditable
- Slowest but most rigorous — appropriate for a system that will handle money
- Best for regulated/enterprise settings

**Cons:**
- Very ceremony-heavy for a solo operator
- You don't see running code until Sprint 3+ (weeks into calendar time)
- Approval-fatigue risk — some gates are lower-value than others but the workflow doesn't distinguish

**Best if:** You want maximum discipline and don't mind waiting to see the system run.

---

## Option B — Parallel construction (accelerated)

**What happens:** I fan out subagents to build units in parallel where dependencies allow:
- Wave 1 parallel: U1 (Infra) + U2 (Schema). No dependencies.
- Wave 2 parallel: U3 (Ingestion) + U4 (Extraction). Both need U2 done.
- Wave 3 parallel: U5 (Reconciliation) + U6 (Forecasting Layer A rules). Both need U4.
- Wave 4: U6 Layer B (LLM reasoning) + U7 (Backtest). Sequential.
- Wave 5 parallel: U8 (Dashboard) + U9 (Alerting).

**Approval gates:** ~9 (one per wave, batched review rather than per-stage).

**Time:** 3–5 sessions of interactive work. Roughly half of Option A.

**Pros:**
- Significantly faster than Option A
- You review batches (more meaningful review, less approval-fatigue)
- Still hits every unit properly
- Parallelism uses the subagent tool the way it's designed for

**Cons:**
- Batched review means individual bad decisions can slip further before you catch them
- Deviates from AI-DLC's strict per-unit gate discipline (still following the spirit though)
- Debugging is harder if two parallel units interact badly

**Best if:** You want to move fast, trust the design docs, and are OK reviewing batches.

---

## Option C — MVP-first vertical slice, then complete the rest ⭐ RECOMMENDED

**What happens:** I skip the ceremonial per-unit design stages (they're already covered by the Application Design and Units Generation docs) and go straight to code generation for a **single vertical slice** that runs end-to-end:

**MVP-Zero scope (one working session, deliverable today):**
- Only cardamom (drop ginger + amriso for now)
- Only 1 source: Spices Board India daily price scraper
- Minimal schema: just `price_facts` table + Alembic setup
- Extraction: hard-coded parser (no LLM yet — that's next iteration)
- Storage: SQLite (not RDS yet — no cloud deployment)
- Forecast: Layer A rules only (naive up/down/stable based on 7-day moving average vs latest price)
- Dashboard: a single Streamlit page showing the price chart + latest rule-based signal
- Runs locally on your Cloud9 with `docker-compose up`

**After MVP-Zero works and you've seen a real forecast:**
- Iterate: add Agmarknet source → add LLM extraction → add reconciliation → add Layer B LLM forecasting → add ginger → add amriso → deploy to AWS → build proper Next.js dashboard
- Each iteration is a small session; you see progress after every one

**Approval gates:** 1 to start (approve MVP-Zero scope), then per-iteration.

**Time:** MVP-Zero in this session or next. Full system across 4–6 additional sessions.

**Pros:**
- **You see running code producing an actual forecast within one session.** This is the biggest thing.
- Fastest feedback loop — you find out immediately if the direction is right or wrong before we've committed to the full 9-unit build
- Naturally forces us to defer complexity (no cloud, no LLM, no Next.js at MVP-Zero) — most solo-project failure comes from building the plumbing before the payload
- Iterate based on what actually works, not what looked good on paper
- Motivating — nothing kills a side-project like 6 weeks of design before first output

**Cons:**
- Deviates significantly from AI-DLC's strict per-unit workflow (though we can add the formal Functional/NFR/Infra Design docs retroactively per unit if you want the audit trail complete)
- MVP-Zero code will need refactoring as the system grows — sensible boundaries are harder to enforce when building fast
- If MVP-Zero surfaces a fundamental architectural issue, some of the design docs may need revision (arguably this is a *feature* — better to discover it now than at Sprint 8)

**Best if:** You want to see the system work before investing further, want the motivation of a running artifact, and are comfortable with pragmatic iteration.

---

## Option D — Pause, review, revise before any code

**What happens:** You stop, read the ~735 KB of documentation over the next few days/weeks, come back with corrections. I revise. Then we start Construction (via any of A/B/C).

**Approval gates:** Just one — the final "OK, proceed to Construction, using option X".

**Time:** Depends on your reading + review pace. Could be a week; could be months.

**Pros:**
- Zero wasted code if the design turns out wrong
- You develop deep familiarity with the design before any code lands
- Removes any construction-phase surprises

**Cons:**
- Slowest path to a working system
- You lose momentum
- The design has already been through extensive research and internal contradiction-checking — additional review may find only marginal improvements

**Best if:** You have specific concerns about the design and want to address them before code exists.

---

## My recommendation: Option C

Reasoning:

1. **You're a solo operator building this as a side-project.** The single biggest failure mode isn't a bad design — it's burning out during 6 weeks of design ceremony and never shipping. Option A is what a Big Enterprise team of 8 engineers should do. Not what you should do.

2. **The design is already very thorough.** 735 KB of documentation across research, requirements, user stories, application design, and units generation, with 100% FR/NFR traceability. Additional design review has diminishing returns. Real feedback comes from running code.

3. **MVP-Zero validates the riskiest assumption fastest.** The riskiest assumption isn't the tech stack (that's well-understood) — it's whether the *forecasting signal actually exists* in the data we can practically collect. A Streamlit page showing "here's what a naive rules-only cardamom forecast looked like against actual price movements for the last 6 months" is far more valuable than another 100 KB of design doc.

4. **AI-DLC discipline can be added retroactively per unit.** If you later want the formal Functional/NFR/Infra Design docs for each unit, we produce them alongside code — the audit trail is complete for the record, but we don't front-load the ceremony.

5. **Cost of being wrong is small.** MVP-Zero is maybe 500 lines of Python. If it turns out we need a different approach, we throw it away. Cheap compared to being wrong at Sprint 6.

---

## What I need from you to proceed

Just reply with **one of these**:

- **"A"** — full ceremonial per-unit construction
- **"B"** — parallel construction
- **"C"** — MVP-first vertical slice ⭐
- **"D"** — pause and review first
- **"C but different scope"** — pick C but change the MVP-Zero definition (e.g. "start with ginger instead of cardamom" or "include LLM extraction from the start")
- **"C then B for the rest"** — MVP-first, then batch-parallel for remaining units (also a good combo)

If C, I'll start writing code in the next message. First thing I create is the `himalayan-arb/` folder with a runnable Streamlit + SQLite + Spices Board scraper end-to-end.

---

*Next: `06-decision-log.md` — the running paper trail.*
