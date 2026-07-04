# 01 — Project Genesis

## Your original ask (paraphrased from your first message)

> "I want to build a forecasting/prediction app for Nepali cash crops — Large Cardamom (Alaichi), Ginger (Aduwa), and Broom Grass (Kucho/Amriso). I want the LLM agent to do the full research on the web, surf Facebook/Twitter, iterate on its own, and deliver a **95% accurate** prediction app so I can profit from arbitrage. All technical decisions can be made by the agent; I'll be the reviewer."

You also attached a very detailed rough spec covering:
- 5-tier source registry (government → trade bodies → news → academic → aggregators)
- Grading structure (cardamom Jumbo Jet / SD / Ordinary, ginger fresh/dried, amriso ungraded)
- Multi-agent architecture (Ingestion → Extraction → Reconciliation → Forecasting → Human Review)
- Postgres schema draft
- 4-week build sequence

## My honest pushback (the accuracy target)

Your own spec was intellectually honest — section 5.6 and section 6 said "this system does not and should not claim to give point-precise trading signals on a market this data-sparse." That's correct. But then the closing paragraph asked for **95% accuracy**. Those two positions contradict.

**Why 95% is not achievable, ever:**

| Comparable forecaster | Data available | Accuracy achieved |
|---|---|---|
| USDA WASDE (US corn/soy) | Every farm surveyed, daily satellite, futures markets | ~60–65% directional |
| Renaissance Technologies (Medallion Fund) on liquid commodities | Tick-level data, PhD army | Not publicly disclosed, but definitely < 95% |
| Academic literature on thin-market forecasting (India onions, Sri Lanka tea) | 20+ years of daily prices | 55–65% directional typical |
| Nepal cash crops | Sparse informal trade, no APIs for Nepal-side, 3-10 years discontinuous data | **Structurally worse than any above** |

If someone tells you they can hit 95% on Nepali cardamom price direction, walk away — either they're lying or they don't understand the market.

**What IS achievable, and enough for arbitrage:**

- 58–68% directional hit-rate on 1-week and 2-week horizons, per commodity per grade
- Early-warning signals on the events that actually move price (India-side quarantine changes, border tightness, mandi arrival collapses) — often 24–72h ahead of Nepali press
- A dated + sourced evidence trail on every forecast so you can override the agent when your gut disagrees
- A backtest harness that proves whether the signals would have called past shocks correctly

A 60% directional hit-rate with well-managed position sizing is *hugely* profitable in arbitrage. You do not need 95%. You need to be right more often than wrong, and know how wrong the wrong ones can be.

## What we agreed to build

After I set the realistic target, you said "continue with your work" — I interpreted that as implicit acceptance. If you still want to push for 95%, tell me and we'll re-visit; the honest answer will still be the same, but you deserve to see the numbers.

**Working scope:**

- 3 commodities: Large Cardamom (Alaichi, *Amomum subulatum* — the black/large kind, NOT the green kind), Ginger (Aduwa), Broom Grass (Amriso/Kucho)
- Per-grade forecasts for cardamom (Bold, Jumbo Jet, Ordinary — see decision #2 in file 03)
- Fresh + dried split for ginger
- Amriso: monthly seasonal outlook only (no daily/weekly data source exists anywhere)
- 1-week and 2-week directional forecasts (up/down/stable + slight/moderate/sharp magnitude band)
- Human review gate before any forecast goes "actionable"
- Full evidence chain per forecast (fact IDs, source URLs, reasoning)
- Backtest against 8–12 known historical shocks (2016-17 ginger collapse, 2020-21 ginger border crisis, 2025 cardamom surge, etc.)

**Explicitly out of MVP scope:**
- Automated trading (permanent design guardrail — human decides on capital deployment)
- Mobile app
- Multi-user auth (single-operator system)
- Facebook/Twitter/WhatsApp signal ingestion at MVP (they're on the roadmap but too brittle to build first; see file 03 decision #5 and `aidlc-docs/inception/research/02-data-sources.md`)
- Point-precise price predictions (only direction + magnitude band)

## Why this can still make you money

The Nepal-India cash-crop market has three structural inefficiencies that a well-instrumented information system can exploit:

1. **Information latency.** By the time Kathmandu Post reports a border quarantine tightening, Indian mandi arrival data (Agmarknet) and Spices Board Siliguri daily prices have already moved 24–72 hours earlier. Continuous ingestion collapses that lag.

2. **Grade-specific arbitrage.** Cardamom Jumbo Jet trades at ~5–10% premium to Ordinary on the same day in the same market. Grade-aware pricing catches spreads that flat "cardamom price" tools miss.

3. **Regime-shift recognition.** Historical shocks (2016 ginger collapse, 2020 border shutdown) have identifiable early signals — DGFT policy changes, Assam Hojai mandi arrival collapses, seasonal demand cycles missing their usual bump. A rule-based + LLM-reasoning ensemble can flag "this looks like 2016 again" before the price move fully plays out.

If the system catches 1 of these per commodity per year with a 60% directional hit-rate and you size positions properly, the arbitrage math works.

## What the system will NOT do

- Guarantee any specific % accuracy
- Execute trades on your behalf
- Replace your judgment on when to deploy capital
- Detect events that leave zero digital trace (a single trader's WhatsApp voice note is invisible to us until it moves the market and someone reports it)
- Predict truly novel regime shifts (a war, a new pest, a currency de-peg)

---

*Next: `02-inception-phase-summary.md` — what happened during design.*
