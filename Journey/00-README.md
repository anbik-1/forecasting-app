# Journey — Nepal Cash-Crop Price Forecasting Agent System

> **What this folder is:** a human-readable running story of how this project has evolved — every decision made, every option rejected, what's done, what's next, and how the system is thinking. Read this before diving into the formal `aidlc-docs/` documents.
>
> **What this folder is NOT:** the formal specification. That lives in `aidlc-docs/`. Journey files are the story; aidlc-docs are the contract.

---

## Read order (top to bottom)

| # | File | Read time | Purpose |
|---|---|---|---|
| 00 | `00-README.md` (this file) | 2 min | Index + TL;DR |
| 01 | `01-project-genesis.md` | 5 min | The original ask, my honest pushback, what we agreed to build |
| 02 | `02-inception-phase-summary.md` | 8 min | What happened during Inception (research → requirements → design) |
| 03 | `03-key-decisions.md` | 6 min | The 5 big decisions made, with rationale and what was rejected |
| 04 | `04-current-state.md` | 3 min | Where we are right now, what exists on disk |
| 05 | `05-whats-next.md` | 5 min | The 4 options for Construction phase, my recommendation |
| 06 | `06-decision-log.md` | ongoing | Running log — appended every time a decision is made |
| 07 | `07-glossary.md` | 3 min | Cardamom grades, forecasting terms, acronyms explained |
| 08 | `08-mvp-zero-milestone.md` | 5 min | **MVP-Zero shipped — first working forecast, what was proven** |
| 09 | `09-honest-status.md` | 5 min | **HONEST STATUS: 15% done, 85% remaining, itemized checklist** |

Total: ~40 min to fully catch up on where this project stands.

**For a fast status check: read only file 09.**

---

## TL;DR (30 seconds)

**Goal:** Build a multi-agent LLM system that ingests open-source information about Nepal's cash crops (Large Cardamom, Ginger, Broom Grass), extracts dated/sourced facts, reconciles contradictions, and produces directional price forecasts to support arbitrage trading — with a human review gate.

**Realistic accuracy target:** 58–68% directional hit-rate on 1-week and 2-week horizons per commodity per grade. (NOT the 95% you initially asked for — no forecaster on Earth achieves that on this kind of market. See `01-project-genesis.md` for why.)

**Where we are:** Inception phase complete. Full documentation stack produced (~735 KB across research, requirements, user stories, workflow plan, application design, units generation). Zero application code written yet.

**What's next:** You decide how aggressive to be in the Construction phase — 4 options in `05-whats-next.md`. My recommendation is Option C (MVP-first spike) to get a runnable end-to-end vertical slice for cardamom-only before ceremonial per-unit design for the remaining 8 units.

---

## Two-folder mental model

| Folder | Purpose | Audience | Length |
|---|---|---|---|
| `Journey/` | Story: why we made each decision, what's next | You (the operator) | ~30 min read |
| `aidlc-docs/` | Specification: formal FRs, NFRs, schemas, traceability | Any engineer implementing | ~4 hours read |
| `himalayan-arb/` (future) | Actual application code | Runtime | N/A |

If you disagree with anything in `Journey/`, tell me and I'll revise BOTH the journey file AND the corresponding formal doc in `aidlc-docs/` — they stay consistent.

---

## Project codename

**himalayan-arb** — working title. The Journey files use this name for the eventual code folder. Change it any time; I'll rename everywhere.

---

## How to use this folder

1. Read files 00 → 05 in order (about 30 min). This tells you the full story so far.
2. Skim `06-decision-log.md` for the paper trail.
3. When you have feedback, either:
   - Reply in chat with what to change, OR
   - Edit any Journey file directly and I'll pick up the changes on next iteration
4. After you approve the direction, tell me which of the 4 options in `05-whats-next.md` to proceed with.

---

*Last updated: 2026-07-04T06:25:32Z (after Inception phase completion, before Construction phase begins)*
