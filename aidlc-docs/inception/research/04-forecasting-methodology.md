# 04 — Forecasting Methodology (Track 4 of 4)

**Author role:** Quantitative researcher, thin/informal commodity markets
**Scope:** Large Cardamom (*Amomum subulatum*), Ginger (*Zingiber officinale*), Broom Grass (*Thysanolaena latifolia* / Amriso), Nepal-India cross-border trade
**Date of research:** 2026-07-03
**Audience:** Requirements/architecture teams for the `himalayan-arb` system
**Status:** DRAFT for review

---

## 0. Executive Summary — what will and will not work

### What WILL work (defensible)

1. **Directional forecasts (up / flat / down)** on **1-week and 2-week horizons** for Large Cardamom (top grades) and Ginger (dried), driven mostly by a **structural rules layer + LLM evidence-synthesis layer**, with a naive/seasonal-naive baseline as a floor. Expected honest hit-rate: **58–68%** vs. a ~40–45% coin-flip-plus-persistence baseline (see §10).
2. **Event-driven "shock alerts"** — the system is *especially* useful for calling large moves triggered by named events (border/quarantine actions, DGFT notices, festival demand pulses, monsoon anomalies). These are the moves that pay for the platform. Precision on shock calls can plausibly exceed 70% *if* the event calendar and border-status feeds are healthy.
3. **Confidence-scored, evidence-linked outputs** — every forecast is auditable back to ≥3 dated, tiered facts. This is the product's real moat, not raw accuracy.
4. **Grade-spread inheritance** — anchor on the most-reported grade (Cardamom "Bold" / Ginger "Dried A"), forecast other grades as bounded percentage spreads with historical priors.

### What WILL NOT work (do not promise)

1. **Point-price forecasts to ±5% on any horizon.** Nepal price series are too thin, too grade-heterogeneous, too event-driven. Any single-number price prediction is theatre. USDA WASDE — the world's best-resourced ag price forecaster with dense USA data — is only calibrated at implied confidence for soybeans, and not corn (Isengildina-Massa & Sharp, U. Illinois evaluation).¹
2. **≥95% accuracy of any kind.** The literature ceiling for directional accuracy on liquid, well-instrumented ag commodities (corn, soy, rubber) with SOTA hybrid deep-learning models sits in the **60–75%** range on 1–5 day horizons and degrades on longer ones.²³ Nepal cash crops are strictly harder — thinner data, more regime shifts, more informal trade.
3. **Pure ML models trained end-to-end.** With 3–10 years of noisy, gap-ridden, grade-mixed monthly-ish price data, any deep model will memorise noise. This is a textbook thin-data regime — hybrid/structural approaches dominate.⁴
4. **Broom grass short-horizon forecasts.** Amriso is a low-frequency (annual harvest, Oct–Dec), low-price-volatility commodity with almost no daily reporting. Any horizon shorter than **~1 month** is noise; useful forecasting is *seasonal* not *tactical*.
5. **3-month horizons for anything.** With this signal set, 3-month forecasts collapse to seasonality-plus-noise. Publish them only as "seasonal outlook" bands, never as directional calls.

### Three methodology decisions that most affect UX and infrastructure

(Detailed at the end of this document — §11.)

1. **Publish only 1-week and 2-week directional forecasts** — everything else is a "seasonal outlook" or an "event alert." This kills a lot of UI real estate.
2. **The Event Calendar is a first-class DB table with human editors, not a config file** — this requires an editor workflow, versioning, and RBAC in the app.
3. **Every forecast is a JSON object with a mandatory evidence array of fact-store IDs** — this forces the fact-store schema and the UI to be evidence-first, not chart-first.

---

## 1. Forecast Target Definition

### 1.1 What we forecast (defensible)

**PRIMARY OUTPUT: Directional class + magnitude band + confidence.**

```
direction ∈ {UP, FLAT, DOWN}
magnitude ∈ {SLIGHT (±0–3%), MODERATE (±3–10%), SHARP (±10–25%), CRISIS (>25%)}
confidence ∈ [0.0, 1.0]  // machine-generated, see §6
horizon ∈ {1w, 2w, 1m_seasonal_outlook}
```

**Why not point-price:** With 3–10 years of monthly-ish per-grade data, there is not enough signal-to-noise to fit a calibrated point forecast. Any "Rs 2,437/kg on 2026-07-17" claim is spurious precision. Directional + banded is the *maximum defensible resolution*. This is consistent with the practice of experienced commodity desks that quote "range views" rather than points on illiquid crops.

**FLAT is a real class, not a residual.** Defined operationally: expected close-to-close move within ±2% of the 4-week rolling mean absolute weekly move for the commodity/grade. If the model cannot separate UP/DOWN from noise, it MUST emit FLAT — this is the honesty valve.

### 1.2 Horizons — publish vs. suppress

| Horizon | Publish? | Rationale |
|---|---|---|
| **1 week** | ✅ Directional + magnitude | Most Tier-1 leading signals (Agmarknet arrivals, Siliguri auction, border status) have 3–10 day informational lead-time on Nepal border price. Sweet spot. |
| **2 weeks** | ✅ Directional + magnitude | Captures the typical event-propagation window (quarantine → mandi impact → Nepal price). |
| **1 month** | ⚠️ Publish ONLY as "seasonal outlook band" | Beyond 2 weeks, structural rules dominate over signals; framing must reflect that. |
| **3 months** | ❌ Do NOT publish as directional forecast | Signal-to-noise collapses. Publish only as a harvest-cycle narrative. |
| **Intraday / daily** | ❌ | Nepal price data is not daily-reliable; false precision. |

### 1.3 Per-commodity, per-grade scope

| Commodity | Publish per grade? | Anchor grade | Method |
|---|---|---|---|
| **Large Cardamom** | Yes, 3 grades | Bold (most-reported) | Forecast Bold directly; SD / Jumbo Jet / Ordinary as % spread from Bold (see §8) |
| **Ginger — Dried** | Yes | Dried "A" or common trade grade | Direct |
| **Ginger — Fresh** | Yes | Ungraded avg | Direct; note fresh-dried spread as a diagnostic |
| **Broom Grass (Amriso)** | Single line, seasonal only | Ungraded | No weekly forecasts. Monthly seasonal outlook only. |

---

## 2. Signal Taxonomy

**Legend:**
- **Lag** = how far ahead of the Nepal border-hub price this signal typically leads (negative = lagging confirmation).
- **Direction** = sign of effect on Nepal price when the signal increases.
- **Weight** = default confidence weight in [0, 1], used in the confidence formula (§6). Empirical; will be recalibrated after backtest.

| # | Signal | Data source | Cadence | Lag (days) | Direction if ↑ | Weight | Commodity applicability |
|---|---|---|---|---|---|---|---|
| S1 | India Agmarknet mandi arrivals (Siliguri, Guwahati for cardamom; Delhi, Kochi, regional for ginger) | agmarknet.gov.in scraped daily; also CEDA-Ashoka mirror | Daily | −7 to −14 (leads) | Arrivals ↑ → Price ↓ | 0.85 | Cardamom, Ginger |
| S2 | Spices Board of India daily auction price (Siliguri for large cardamom; Kochi for small — DO NOT CONFUSE, see §9) | indianspices.com | Daily | −3 to −7 (leads, near-real-time proxy) | Price ↑ → Nepal Price ↑ | 0.90 | Cardamom (large only), Ginger (indirect) |
| S3 | Border / quarantine event status (Kakarbhitta, Birtamode, Mechi, Biratnagar) | News monitoring + trader association notices | Event-driven | 0 (event day) to +14 (impact realised) | Restriction ON → Nepal Price ↓ (supply-side glut) | 0.95 (when event is confirmed by ≥2 tier-1 sources) | Ginger primarily; Cardamom secondarily |
| S4 | India DGFT notifications (import/export policy) | DGFT website, gazette | Event-driven | 0 to +30 | Depends on notice | 0.90 | All |
| S5 | Seasonality — harvest calendar | Deterministic (see §4 calendar) | Annual, phased | Deterministic | Harvest peak → Price ↓; lean season → Price ↑ | 0.75 (structural prior, not signal) | All |
| S6 | Nepal customs / trade data (DoC, Kakarbhitta customs office) | Monthly published | Monthly | +30 (lagging confirmation) | Exports ↑ → Nepal Price stable/↑ | 0.60 | All (confirmation only) |
| S7 | Trader / association quotes (FLCEN for cardamom, Ginger Producers Association, Amriso traders) | News quotes, direct outreach | Weekly-ish | 0 to −7 | Bullish tone → Price ↑ | 0.55 (single-source cascade risk, see §9) | All |
| S8 | India retail / wholesale spot at destination mandis (Delhi Azadpur, Mumbai Vashi) | Agmarknet, IndiaMart, wholesale trade press | Daily | −5 to −10 | ↑ Retail → ↑ Nepal border ask | 0.65 | Ginger primarily |
| S9 | Weather / monsoon anomalies (IMD India, Nepal DHM, ICIMOD) | Seasonal indices (IOD, ENSO); monthly rainfall departures | Weekly-monthly | −30 to −90 (next-season supply) | Poor monsoon → Next-season Price ↑ | 0.50 (long-lead, weak coupling) | Cardamom & Ginger (Amriso less sensitive) |
| S10 | Indian festival & wedding demand cycles | Hindu calendar (Panchang), Ramadan, Christmas exports | Deterministic | −14 to −21 (demand builds pre-festival) | Festival approach → Price ↑ | 0.75 | Cardamom (all festivals), Ginger (winter demand), Amriso (Diwali/Tihar) |
| S11 | INR/NPR forex rate | Nepal Rastra Bank fix; XE | Daily | 0 | Mostly pegged (1 INR ≈ 1.6 NPR); watch for peg strain | 0.20 (usually flat but monitored) | All |
| S12 | Weather station observed anomalies during harvest (hail, unseasonal rain) | Nepal DHM, IMD, regional news | Event-driven | 0 to +7 | Damage event → Price ↑ | 0.80 (when corroborated) | Cardamom (curing sensitive), Ginger (rot risk) |
| S13 | Global spice trade press sentiment (Commodity Board Bremen, CMB, Spice Business) | Trade press RSS | Weekly | −7 to −14 | Bullish → Price ↑ | 0.40 (regional bias) | Cardamom |
| S14 | India domestic production forecasts (Spices Board, Ministry of Agriculture) | Quarterly / seasonal | Quarterly | −60 to −90 | India shortfall → Nepal Price ↑ | 0.70 | Cardamom, Ginger |
| S15 | Middle-East / Gulf demand pulses (Ramadan lead-up, Hajj season) | Deterministic + trade press | Annual, deterministic | −30 to −45 | Ramadan approach → Price ↑ | 0.65 | Cardamom (large cardamom is Middle-East staple) |

### 2.1 Signal-tier mapping to Source Registry

Signals are cross-referenced to the 5-tier Source Registry (Track 2 deliverable). Tier assignment governs **default trust** in the confidence formula:

- **Tier-1 (Official gov / auction)** → S1, S2, S4, S6, S9, S11, S14 — highest trust
- **Tier-2 (Trade bodies)** → S7, S13, S15 — medium trust, single-source cascade risk
- **Tier-3 (News)** → S3 (event framing), S12, S8 — trust when ≥2 independent
- **Tier-4 (Academic)** → structural priors, not real-time signals
- **Tier-5 (Aggregators)** → S1 mirror, S8 — verify against Tier-1

---

## 3. Forecast Model Form — Hybrid architecture

Given data scarcity, we DO NOT train a monolithic ML model. We compose four layers, each with a specific role, and reconcile their outputs.

### 3.1 Layer A — Rule-Based Structural Model

Deterministic encoding of known cause-effect relationships derived from the historical record and trade literature. Rules are versioned, human-editable, and audit-logged.

**Rule format:**
```yaml
rule_id: R-GIN-QUAR-001
commodity: ginger
trigger:
  signal: S3
  condition: "quarantine_active == true AND border == 'Kakarbhitta'"
effect:
  direction: DOWN
  magnitude_band: SHARP        # 10–25%
  horizon_days: [7, 28]        # effect realised 1–4 weeks after trigger
  confidence_prior: 0.80
provenance:
  - kathmandupost_2016-01-09_india-bars-entry
  - kathmandupost_2017-07-22_ginger-exports-resumed
  - kathmandupost_2020-07-07_virus-hits-export-trade
last_reviewed: 2026-07-03
```

**Initial rule set (v0, ~25 rules across the 3 commodities):**

- **R-GIN-QUAR-001:** India quarantine/GST/border action on Nepali ginger → **DOWN SHARP** in 1–4 wks. Provenance: 2016, 2017, 2020 events (Kathmandu Post archive).
- **R-GIN-INDIA-SHORT:** India ginger production shortfall (S14 signal) → Nepal price **UP MODERATE** with 4–8 wk lag. Provenance: 2023 ginger surge (Rs240–250).
- **R-CAR-RAMADAN:** T-30 days from Ramadan start → cardamom **UP SLIGHT-to-MODERATE** absent contrary signals. Provenance: 2024/2025 pre-Ramadan spikes.
- **R-CAR-HARVEST:** Sep–Nov harvest window peak → **DOWN SLIGHT-to-MODERATE** on top grades absent demand shock. Deterministic.
- **R-CAR-INDIA-PROD-DOWN:** Indian large cardamom production concern reported (S14) → **UP MODERATE**. Provenance: 2026 The Hindu report.
- **R-AMR-TIHAR:** Sep–Oct broom grass harvest + T-4 wks to Tihar/Diwali → demand-side **UP SLIGHT**; post-Tihar **DOWN SLIGHT**. Deterministic.
- **R-CAR-MONSOON-ANOM:** Eastern-Nepal monsoon rainfall departure > +30% or < −30% (S9) → **UP MODERATE** for next-year cardamom (long-lead). Provenance: MDPI 2019 modelling paper (Nepal cardamom).⁵
- **R-GIN-MONSOON-EXCESS:** Excess monsoon → rot risk in stored ginger → **UP MODERATE** short-term supply squeeze.
- (…20+ additional rules, one per identified historical mechanism.)

**Output of Layer A:** For each commodity × grade × horizon, a *rule-implied direction, magnitude, and confidence prior*, plus the list of triggering rule IDs.

### 3.2 Layer B — LLM Reasoning Agent

An LLM (Claude or equivalent) consumes:
- Recent fact-store facts (last N days, N per commodity — see §7 staleness)
- Layer A output (rule-implied stance)
- Event calendar entries active in the forecast window
- Historical analogue events retrieved by RAG (see §5 backtest harness)

...and produces:

```json
{
  "commodity": "large_cardamom",
  "grade": "bold",
  "horizon": "2w",
  "direction": "UP",
  "magnitude_band": "MODERATE",
  "confidence": 0.62,
  "evidence": [
    "fact:2026-06-28:agmarknet_siliguri_arrivals_down_18pct",
    "fact:2026-06-30:flcen_bullish_quote_deepak_nepal",
    "fact:2026-07-01:kathmandupost_record_exports_12b",
    "calendar:2026-07-05:pre_ramadan_2027_lead_start"
  ],
  "structural_rules_fired": ["R-CAR-RAMADAN", "R-CAR-INDIA-PROD-DOWN"],
  "conflict_flag": false,
  "reasoning": "Arrivals contraction + bullish trader quote + record-export momentum + Ramadan lead. No offsetting signals in last 10 days. Layer-A rules R-CAR-RAMADAN and R-CAR-INDIA-PROD-DOWN both signal UP. Baseline (seasonal-naive) also UP. Consensus UP MODERATE."
}
```

**Key discipline:**
- The LLM MUST cite fact IDs from the fact-store. Ungrounded claims → forecast rejected.
- The LLM MUST NOT hallucinate prices. All numeric quantities in reasoning must be attributed.
- The LLM sees Layer A's stance but MAY disagree — disagreement sets `conflict_flag=true` and reduces confidence (§6).

This design is consistent with recent literature on retrieval-augmented and agentic LLM forecasting (Ye et al., "Bridging the Last Mile of Time Series Forecasting with LLM Agents", arXiv 2606.02497, 2026; Yu et al., "Time Series Augmented Generation for Financial Applications", arXiv 2604.19633, 2026; Guo et al., "Forecasting Commodity Price Shocks Using Temporal and Semantic Fusion", arXiv 2508.06497, 2025).⁶⁷⁸

### 3.3 Layer C — Naive / Seasonal-Naive Baseline

A minimum-effort baseline that MUST be published alongside every forecast for calibration:

- **Naive:** next-period price = last observed price.
- **Seasonal-naive:** next-period price = price at same week last year.
- **Persistence-directional:** direction = sign of last 4-week trend.

If Layers A+B collectively cannot beat the baseline on backtest, **the forecast is not published** — the UI displays a "system defers to seasonal baseline" state. This prevents overclaiming and is enforced in code.

This is a standard evaluation discipline from the forecasting literature (Hyndman & Athanasopoulos, *Forecasting: Principles and Practice*, 3rd ed.). It is particularly important in thin markets where seasonal-naive is a surprisingly strong benchmark.

### 3.4 Layer D — Reconciliation & Conflict Flagging

```
if Layer A.direction == Layer B.direction:
    published.direction = A.direction
    published.confidence = combine(A.conf, B.conf)   # geometric mean, weighted
    published.conflict_flag = False
elif Layer A.direction ≠ Layer B.direction:
    published.direction = Layer B.direction          # LLM synthesis wins on tie-break, BUT:
    published.confidence = min(A.conf, B.conf) * 0.6 # penalty for disagreement
    published.conflict_flag = True
    published.conflict_note = "structural rule says X, evidence synthesis says Y"

if Layer C (baseline) disagrees strongly with published direction AND published.confidence < 0.5:
    published.direction = FLAT
    published.suppressed_alt = { ... }               # store what we would have said
```

### 3.5 Pipeline pseudocode

```
FUNCTION generate_forecast(commodity, grade, horizon, as_of_date):

    # --- 1. Fetch signals ---
    facts = fact_store.query(
        commodity=commodity,
        since=as_of_date - staleness_window(commodity),
        tiers=[1,2,3]
    )

    calendar_events = event_calendar.active_in(
        window=[as_of_date, as_of_date + horizon_days(horizon)]
    )

    # --- 2. Freshness gate ---
    if not tier1_signals_fresh(facts, commodity):
        RETURN forecast(direction=FLAT, confidence=0.0,
                        reason="Tier-1 signals stale, deferring to seasonal baseline")

    # --- 3. Layer A: structural rules ---
    rule_matches = rule_engine.evaluate(facts, calendar_events, commodity)
    layer_a = aggregate_rule_directions(rule_matches)

    # --- 4. Layer C: baseline (compute FIRST, before LLM, to keep LLM honest) ---
    baseline = seasonal_naive_directional(commodity, grade, as_of_date, horizon)

    # --- 5. Layer B: LLM reasoning ---
    analogue_events = rag_retrieve_analogues(facts, calendar_events, top_k=3)
    layer_b = llm_agent.forecast(
        facts=facts,
        rules_fired=rule_matches,
        calendar=calendar_events,
        analogues=analogue_events,
        baseline_hint=baseline,               # LLM sees baseline, told to justify any disagreement
        constraints={
            "must_cite_fact_ids": True,
            "no_new_numbers": True,
            "commodity_scientific_name": scientific_name(commodity)  # anti-confusion
        }
    )

    # --- 6. Layer D: reconcile ---
    published = reconcile(layer_a, layer_b, baseline)

    # --- 7. Confidence scoring ---
    published.confidence = confidence_score(
        freshness=freshness_score(facts, commodity),
        n_corroborating_facts=count_independent(facts, published.direction),
        conflict_count=fact_store.conflict_count(commodity, grade),
        analogue_hit_rate=backtest.hit_rate_on_analogues(analogue_events),
        layer_agreement=(not published.conflict_flag)
    )

    # --- 8. Persist ---
    forecast_store.write(published)
    audit_log.write(inputs=facts, rules=rule_matches, llm_prompt=..., llm_output=layer_b)

    RETURN published
```

---

## 4. Event Calendar as First-Class Object

### 4.1 Schema

```sql
CREATE TABLE event_calendar (
    event_id           UUID PRIMARY KEY,
    event_type         TEXT NOT NULL,   -- 'harvest', 'festival', 'policy',
                                        -- 'border', 'monsoon', 'weather_anom'
    commodity_scope    TEXT[],          -- ['large_cardamom','ginger'] or ['all']
    region_scope       TEXT[],          -- ['nepal_east','india_siliguri', ...]
    start_date         DATE NOT NULL,
    end_date           DATE,            -- NULL for point events
    recurrence         TEXT,            -- 'annual', 'lunar', 'one_off', 'variable'
    expected_effect    JSONB,           -- {"direction":"UP","magnitude_band":"MODERATE","lag_days_min":7,"lag_days_max":28}
    confidence_prior   NUMERIC(3,2),    -- 0.00–1.00
    source_refs        TEXT[],          -- fact IDs or URLs establishing this event
    editor             TEXT NOT NULL,
    editor_notes       TEXT,
    created_at         TIMESTAMPTZ,
    updated_at         TIMESTAMPTZ,
    version            INT NOT NULL DEFAULT 1,
    status             TEXT NOT NULL    -- 'draft','active','superseded','retracted'
);

CREATE INDEX idx_event_active_window ON event_calendar (start_date, end_date)
    WHERE status = 'active';
```

### 4.2 Content — initial calendar (v0)

**Recurring / deterministic:**

| Event | Type | Commodity | Window | Expected effect |
|---|---|---|---|---|
| Large cardamom harvest (Eastern Nepal: Taplejung, Panchthar, Ilam, Sankhuwasabha) | harvest | large_cardamom | Sep–Nov | DOWN SLIGHT on new-crop grades |
| Ginger harvest (Palpa, Salyan, Ilam, Panchthar) | harvest | ginger | Nov–Feb (main), Mar–May (fresh) | DOWN MODERATE on fresh, DOWN SLIGHT on dried |
| Broom grass harvest | harvest | amriso | Oct–Dec | Supply peak, DOWN SLIGHT |
| Dashain / Tihar (Hindu New Year, Nepal) | festival | amriso, ginger | Sep–Nov (lunar) | Amriso UP SLIGHT (Tihar cleaning); ginger UP SLIGHT |
| Diwali (India) | festival | all | Oct–Nov (lunar) | UP SLIGHT (spice demand) |
| Wedding season (India, Nepal) | festival | ginger, cardamom | Nov–Feb; Apr–Jun | UP SLIGHT |
| Ramadan (T-30 lead) | festival | large_cardamom | Lunar, shifts ~11 days/yr | UP MODERATE (Middle-East / Gulf demand) |
| Hajj lead-up | festival | large_cardamom | Lunar | UP SLIGHT |
| Christmas / Winter export | export_cycle | ginger | Nov–Jan | UP SLIGHT (India→Europe spice) |
| Indian monsoon onset | seasonal | ginger, cardamom | Jun–Jul | Watch S9 anomalies |

**Ad-hoc (curator-maintained):**

Each real-world event (a DGFT notice, a quarantine action, a landslide closing Kakarbhitta) becomes an `event_calendar` entry with `recurrence='one_off'`, sourced fact IDs, and human editor sign-off. Auto-drafted by a monitoring agent, promoted to `active` only by a human editor.

### 4.3 How the forecasting agent consumes it

- `event_calendar.active_in([as_of, as_of + horizon])` is invoked in Step 1 of the pipeline (see §3.5).
- Each active event contributes its `expected_effect` as a soft prior into Layer A rule aggregation.
- Long-lead events (Ramadan T−30) are surfaced explicitly in Layer B's prompt.

### 4.4 Human maintenance workflow

- **Curator role:** one designated editor per commodity (small team of 2–4).
- **Weekly review:** curator audits ad-hoc events from the past week, promotes `draft` → `active` or `retracted`.
- **Quarterly review:** curator revisits recurring event effect priors based on the backtest harness output.
- **Change control:** all edits versioned; `superseded` rows preserved for audit.
- **UI:** curator dashboard with side-by-side "system-drafted" vs "curator-edited" diff.

---

## 5. Backtesting Harness

### 5.1 Historical events to test against

Twelve events, chosen for well-documented dated shocks that a well-designed system should have called. Sources: primarily Kathmandu Post archive, Nepali Times, HimalPress, Spices Board of India, corroborated where possible.

| # | Date | Event | Commodity | Expected system signal | Provenance |
|---|---|---|---|---|---|
| E1 | **2016-01-09** | India bars entry of Nepali ginger (customs stopping shipments) | Ginger | DOWN SHARP within 2–4 wks (Nepal border) | Kathmandu Post, 2016-01-09⁹ |
| E2 | **2016-2017 (rolling)** | Ginger sustained price collapse (Rs 190 → Rs 5–32/kg) | Ginger | DOWN CRISIS held over months | Kathmandu Post, 2017-06-19; 2018-02-07¹⁰¹¹ |
| E3 | **2017-07-08 to 2017-07-22** | India unilaterally halts Nepali ginger for 2 weeks | Ginger | DOWN SHARP, recovery signal on 2017-07-22 | Kathmandu Post, 2017-07-22¹² |
| E4 | **2017-10-15 → 2017-10-29** | India imposes 5% GST on Nepali ginger, then removes it | Ginger | DOWN then UP (2-week whipsaw) | Kathmandu Post, 2017-10-15 / 2017-10-29¹³¹⁴ |
| E5 | **2018 (calendar year)** | Large cardamom price collapse from 2016 peak Rs 3000 to Rs 850 (~ −72%) | Large Cardamom | DOWN CRISIS, sustained | Kathmandu Post, 2024-12-31 retrospective¹⁵ |
| E6 | **2020-07-07** | COVID border/export crisis, ginger from Rs 200 → -60% | Ginger | DOWN SHARP | Kathmandu Post, 2020-07-07¹⁶ |
| E7 | **2022-07 (approx)** | Large cardamom low of Rs 700/kg (multi-year trough) | Large Cardamom | DOWN through 2022, FLAT-BOTTOM signal by mid-2022 | Kathmandu Post retrospective¹⁵ |
| E8 | **2022-02-15** | Ginger farmers in Palpa report 95% production plunge | Ginger | UP MODERATE 4–12 wks out (India will pull from Nepal) | Kathmandu Post, 2022-02-15¹⁷ |
| E9 | **2023-07-03** | India ginger shortfall → Nepal price surge to Rs 240–250/kg | Ginger | UP SHARP, driven by S14 India-supply signal | Kathmandu Post, 2023-07-03¹⁸ |
| E10 | **2024-12-27 → 2025-03** | Pre-Ramadan cardamom demand surge (Rs 2075 → Rs 2350+ range) | Large Cardamom | UP MODERATE, R-CAR-RAMADAN rule | Kathmandu Post, 2024-12-31; Nepali Times, 2025-08-20¹⁵¹⁹ |
| E11 | **2025-08-20** | Large cardamom Rs 2350/kg at Birtamode, 7-year high | Large Cardamom | UP MODERATE with arrivals-decline signal | Nepali Times, 2025-08-20¹⁹ |
| E12 | **2025-12-27 → 2026-06** | Record Rs 12 bn cardamom exports (Bold Rs 2600, Jumbo Rs 2425, Ord Rs 2350) | Large Cardamom | UP MODERATE sustained | Kathmandu Post, 2025-12-27; Asia News Network 2026-06-23²⁰²¹ |

**Additional stretch-events to include if data permits:** 2015-09 India blockade (general); Jul 2026 India cardamom production concerns (Hindu report).

### 5.2 Point-in-time data requirement

**Rule:** For each event E at date D, the agent may only consume facts, prices, and calendar entries where `fact.observed_at < D` (strict less-than). This includes:

- No news article published on or after D
- No Agmarknet arrival record dated on or after D
- No fact-store row where `ingested_at >= D` (even if `observed_at < D`, because the ingestion process might itself use future information — this is a stricter but safer discipline)
- Rules layer: use only rules with `last_reviewed < D`
- LLM prompt: date pinned to `D − 1 day`; system prompt states "as of {D − 1}, do not use knowledge of events after this date"

### 5.3 Success metrics

Per event, per horizon (1w, 2w):

| Metric | Definition | Target |
|---|---|---|
| **Directional hit** | Boolean: did the system's direction match the actual realised direction? | ≥ 8 of 12 events for headline events |
| **Lead-time** | Days between system's first correct-directional signal and the event date | ≥ 3 days (positive = correct anticipation; negative = lagging) |
| **False-positive rate** | Rolling 4-week windows around each event where system emitted an UP/DOWN SHARP but no shock occurred | ≤ 15% |
| **Magnitude within band** | Whether the actual move fell inside the emitted magnitude band | ≥ 60% |
| **Confidence calibration** | Reliability plot: forecasts with confidence 0.7 should be right ~70% of the time (Brier score) | Brier ≤ 0.22 |

### 5.4 Preventing look-ahead leakage — enforcement

- **Immutable fact ledger:** every fact in the fact-store has `observed_at` and `ingested_at` fields, both indexed. Backtest queries are gated by both.
- **Frozen rule versions:** the rule engine stores `effective_at` and `superseded_at` timestamps. Backtest evaluates against rule versions active at the target date.
- **Sealed calendar snapshots:** each historical date has a snapshot of `event_calendar` as it existed on that date (using the `version`+`status` fields).
- **LLM data-cutoff pinning:** prompt template includes "You are analysing markets AS OF {date}. Do not use any world knowledge of events after this date. If uncertain, say so." (This is a soft guard — hard guards above are the real protection.)
- **Analogue retrieval strictly historical:** RAG for analogues in Layer B may only retrieve events with `event_date < D`.
- **Automated leakage test:** for a held-out 5-event set, run backtest twice — once with full fact store, once with time-gated fact store — and diff the outputs. Any material divergence → leakage bug.

### 5.5 Backtest deliverables

- `backtest_report.md` after every rule-set or model change.
- Per-event: (predicted direction, predicted magnitude, predicted confidence, actual direction, actual magnitude, hit/miss, lead-time, evidence trail).
- Aggregated: hit-rate table, calibration plot, false-positive count.
- Regression test in CI: any drop in the aggregate hit-rate by more than 5 percentage points fails the build.

---

## 6. Confidence Scoring

Every published forecast carries a machine-computed confidence in [0, 1].

### 6.1 Formula (weighted geometric mean of factors)

```
confidence = geo_mean_weighted([
    freshness_score,           weight=0.30
    corroboration_score,       weight=0.25
    conflict_penalty_score,    weight=0.15
    analogue_backtest_score,   weight=0.15
    layer_agreement_score,     weight=0.15
])
```

Where each subscore ∈ [0, 1]:

**`freshness_score`** — how fresh are the Tier-1 signals?
```
freshness = max(0, 1 − age_days(most_recent_tier1_signal) / staleness_threshold(commodity))
```
`staleness_threshold` per §7.

**`corroboration_score`** — how many independent facts support the forecast direction?
```
n = count of INDEPENDENT sources supporting the direction
    (deduplicated by source-cascade heuristic — see §9)
corroboration = min(1.0, n / 5)      # 5 independent sources → full credit
                                     # < 3 → severely penalised
if n < 3: corroboration *= 0.5       # explicit floor punishment
```

**`conflict_penalty_score`** — active conflicts in the fact-store touching this commodity/grade.
```
conflicts_open = fact_store.conflicts_open(commodity, grade, last=14d)
conflict_penalty = 1.0 / (1 + 0.3 * conflicts_open)
```

**`analogue_backtest_score`** — how did the system perform on the most similar past events?
```
similar = rag_retrieve_similar_setups(current_signals, k=5)
hits = count(similar where backtest_result == 'hit')
analogue = hits / 5
```

**`layer_agreement_score`** — did Layer A (rules), Layer B (LLM), and Layer C (baseline) agree?
```
if all_three_agree:   agreement = 1.0
if two_agree:         agreement = 0.7
if all_disagree:      agreement = 0.3
```

### 6.2 Publishing thresholds

| Confidence | Action |
|---|---|
| ≥ 0.75 | Publish with "HIGH" badge; can trigger alerts |
| 0.55 – 0.75 | Publish with "MEDIUM" badge |
| 0.40 – 0.55 | Publish with "LOW / DIRECTIONAL VIEW" badge |
| < 0.40 | **Do not publish direction.** Emit FLAT + reason string. |

### 6.3 Calibration discipline

- Track empirical hit-rate by confidence bucket on a rolling 90-day window.
- If confidence ≥ 0.75 forecasts are hitting < 65%, the weights above are miscalibrated → retune.
- Publish the calibration table in the app's "Methodology" page.

---

## 7. Staleness Rules — per commodity

| Commodity | Tier-1 staleness threshold | Rationale |
|---|---|---|
| **Large Cardamom** | 7 days | Spices Board Siliguri auction is daily; FLCEN and mandi trade are frequent. If no Tier-1 signal in 7 days, the market view is dead — do not forecast. |
| **Ginger** | 5 days | More volatile; Agmarknet mandi data updates daily; border status can flip in days. Shorter threshold reflects higher event risk. |
| **Broom Grass (Amriso)** | 30 days | Genuinely low-frequency market. Weekly Nepal reporting rare, near-none from India. Any freshness threshold shorter than 30 days would kill all forecasts. |

Beyond the Tier-1 threshold, the pipeline emits FLAT with reason `tier1_stale` (see freshness gate in §3.5 pseudocode).

---

## 8. Grade Disaggregation

### 8.1 Approach

**Anchor-and-spread**, with data-driven fallbacks.

For each commodity:
1. Identify the **anchor grade** — the grade with the densest, most consistent price reporting.
2. Forecast the anchor directly using the pipeline in §3.5.
3. For other grades, forecast **grade-spread**: the historical ratio of grade-X price to anchor price, with narrow (±1σ) drift bounds.

### 8.2 Per-commodity

**Large Cardamom:**
- **Anchor:** Bold (most-quoted in FLCEN and Kathmandu Post reporting).
- **Spreads (historical priors, from 2024–2026 reported quotes):**
  - Jumbo Jet ≈ 0.93 × Bold (±3%)
  - SD ≈ 0.90 × Bold (±3%)
  - Ordinary ≈ 0.87 × Bold (±4%)
  - Badadana / Chotadana: reported too sparsely — use spread from a similar-quality grade with an explicit `sparse_data=true` flag on the output.
- **Rule:** grade spreads compress in bull markets, widen in bear markets — encode as a soft prior in the LLM prompt.

**Ginger:**
- **Anchor:** Dried grade "A" (most consistently reported).
- Fresh ginger tracked separately as an *independent* forecast (different physical market, different demand curve — cannot spread from dried).
- Fresh-to-dried ratio published as a diagnostic.

**Broom Grass (Amriso):**
- Single ungraded line. No disaggregation.

### 8.3 When a grade has thin data

- If < 5 price observations in the last 90 days for a grade → set `direction=FLAT`, `confidence≤0.3`, badge as "sparse data — anchor-derived only."
- Never fabricate a grade forecast from another grade without disclosing the derivation.

---

## 9. Failure Modes to Guard Against

### 9.1 Green vs. Large Cardamom confusion (Amomum subulatum ≠ Elettaria cardamomum)

- **Risk:** The word "cardamom" in trade press and even government data often refers to *small green* cardamom (Elettaria, Kochi/Kerala) rather than *large black* cardamom (Amomum, Sikkim/Eastern Nepal). Their prices are correlated but distinct, and a green-cardamom price spike can be mis-ingested as a Nepal-relevant signal.
- **Guards:**
  - Every ingestion pipeline stage tags `species` explicitly (`amomum_subulatum` | `elettaria_cardamomum`).
  - LLM prompts include: *"Nepal's large cardamom is Amomum subulatum (black cardamom, alaichi). It is NOT small green cardamom (Elettaria). Signals about small cardamom prices are IRRELEVANT unless you can explain a substitution effect."*
  - MCX Cardamom futures on NSE are for **small** cardamom (Kochi) — mark as WEAK-CORRELATION signal, not primary.
  - Spices Board Siliguri auction = large cardamom (correct).
  - Spices Board Kochi auction = small cardamom (do not confuse).
  - Add an anti-confusion unit test: feed the ingestion pipeline a small-cardamom news article and assert it does not surface as a Nepal-cardamom fact.

### 9.2 Reporter-repeats-old-price

- **Risk:** News articles frequently quote stale prices from previous reporting (e.g. "cardamom is currently trading at Rs 2,700" citing 2014 peak).
- **Guards:**
  - Every extracted price fact must include `as_of_date` distinct from `article_published_date`; if the article does not specify, mark `as_of_date=null` and confidence ≤ 0.3.
  - Reject as evidence any price fact where `article_published_date − as_of_date > 30 days` unless explicitly cited as historical.
  - Cross-check: if a "current price" fact differs by >20% from the fact-store 30-day rolling median AND no supporting shock event exists, flag as `stale_price_suspected`.

### 9.3 Single-source cascade

- **Risk:** 100 articles all cite the same FLCEN quote, giving the illusion of consensus.
- **Guards:**
  - Every fact carries a `primary_source_id`. Deduplication for corroboration is by `primary_source_id`, not by article URL.
  - LLM ingestion is prompted: *"Identify the ORIGINAL source of this claim. If this article is quoting another source, use that source as the primary_source_id."*
  - Corroboration score (§6) counts distinct `primary_source_id` values, not article counts.
  - A cascade signature (N articles same day, same claim, one primary source) is logged as `cascade_detected=true` and its contribution to corroboration is capped at 1 regardless of article count.

### 9.4 Confirmation bias in the LLM

- **Risk:** If the input news corpus is bull-heavy, the LLM will echo the bias.
- **Guards:**
  - Prompt discipline: *"For every argument in favour of the direction you propose, list the strongest counter-argument. If no counter-argument exists in the facts, say so explicitly."*
  - Adversarial second-pass: run the LLM a second time with prompt *"Argue for the opposite direction, using the same fact set."* If the counter-argument is materially compelling, downgrade confidence.
  - Track LLM's rolling directional-bias: over 90 days, if > 65% of forecasts are UP, flag `llm_bias_suspected` and audit prompt.
  - Ensure the fact-store deliberately ingests contrarian sources (traders warning of overbought, importers cautioning on ceiling).

### 9.5 Regime change

- **Risk:** After a major shock (e.g. India permanently changes ginger import policy), historical rules stop applying.
- **Guards:**
  - Every rule has `last_reviewed` and `applicable_until` fields. Rules > 24 months without review are auto-flagged for curator attention.
  - Backtest is re-run monthly on a rolling window; if a rule's contribution flips from + to − predictive value over 6 months → auto-flag `regime_shift_suspected`.
  - Publish an "active regime" indicator on the dashboard: which rules are currently believed to hold, when they were last confirmed, and what would falsify them.

### 9.6 Additional traps

- **Grade-code drift:** trader grade names change over time ("SD" meaning shifted). Maintain a grade dictionary with effective dates.
- **INR/NPR desync:** the peg is soft; if it strains, Nepal-INR prices vs NPR prices diverge. Track and flag.
- **Informal-trade blind spot:** a significant volume of the Nepal-India trade is informal (no customs paperwork). Any customs-based signal (S6) systematically understates volume. Note this in confidence weighting.
- **Sampling bias in FLCEN quotes:** traders who talk to the press have position bias. Weight FLCEN sentiment lower than daily auction prints.

---

## 10. Realistic Accuracy Expectations

### 10.1 Anchor to literature

**Comparable-market forecasting studies:**

- **USDA WASDE** (world's best-resourced ag forecaster, USA corn/soy): "not calibrated at the 95% confidence level for both commodities and generally not calibrated for corn, but calibrated for soybeans" (Isengildina-Massa et al., U. Illinois).¹ In other words: even USDA does not achieve 95%. Its *directional* skill vs. naive baselines is only sometimes materially better.²²
- **Deep-learning hybrids on liquid ag commodities:** VMD-BiLSTM-Transformer on rubber prices — 67.1% directional accuracy, 5-day horizon (Preprints 202603.2461).² CEEMDAN + TDNN hybrid on ag commodities — mid-60s to low-70s directional (Nature Sci Rep, 2024).⁴ These are with dense daily prices and mature markets.
- **LLM/agentic commodity forecasting:** Guo et al. 2025 (arXiv 2508.06497) claim AUC 0.94 / accuracy 0.91 for commodity shock classification — but that is *shock/no-shock* binary at short horizon on a chosen test set; not directly comparable to open-ended directional forecasting.⁸
- **Nepal-specific:** the KVPI paper (Kalimati Vegetable Price Index, arXiv 2605.30720, 2026) — best-effort ensemble on Nepal wholesale prices — reports RMSE gains over ARIMA but does not claim high directional hit-rates on individual crops.²³ Springer 2024 study on Nepal large-cardamom production instability²⁴ notes high year-to-year variance driven by climate and disease, consistent with our expectation that price series have irreducible noise.

**Naive baselines:**
- Random directional (up/down) with 3 classes including FLAT: ~33% baseline.
- Persistence (last direction repeats): typically 45–55% depending on autocorrelation.
- Seasonal-naive: often 50–60% on strongly seasonal series.
- **Our target:** consistently beat seasonal-naive by 5–15 percentage points on 1–2 week horizons.

### 10.2 Expected hit-rate table (honest)

Directional hit-rate (UP/FLAT/DOWN, 3-class), out-of-sample, over multi-year backtest, with the hybrid pipeline described above:

| Commodity / grade | 1 week | 2 weeks | 1 month (seasonal) | 3 months |
|---|---|---|---|---|
| **Large Cardamom — Bold (anchor)** | **60–68%** | **58–66%** | 55–62% (as outlook) | ❌ Do not publish |
| Large Cardamom — Jumbo/SD (derived) | 55–62% | 55–62% | 50–58% | ❌ |
| Large Cardamom — Ordinary (derived) | 52–60% | 50–58% | 48–55% | ❌ |
| **Ginger — Dried A (anchor)** | **58–66%** | **56–64%** | 52–60% | ❌ |
| Ginger — Fresh | 55–62% | 52–58% | 50–56% | ❌ |
| **Broom Grass (Amriso)** | ❌ No weekly forecast | ❌ | **60–72%** (seasonal only, harvest-vs-Tihar mechanics) | ❌ |
| **On-event / shock precision** | 65–78% (event-conditional) | 65–75% | — | — |

**Interpretation:**
- Baseline for a coin-flip on 3 classes ≈ 33%. Persistence-plus-seasonal ≈ 45–55%.
- The system should beat that baseline by 5–15 percentage points on its primary published horizons.
- **On event-driven shocks specifically, we expect materially higher precision** — this is where structural rules dominate and where the platform's evidence-first approach pays off.
- No credible methodology promises ≥ 80% on this data. Anyone claiming that is either fitting to noise, cherry-picking a window, or defining "accuracy" loosely.

### 10.3 Statistical significance caveat

With only ~12 shock events for backtest and 3–10 years of weekly data (~150–500 obs per commodity), a 5-percentage-point improvement in hit-rate is *not* strongly statistically distinguishable from noise. We should:
- Report McNemar's-test p-values against the seasonal-naive baseline.
- Treat any single-backtest result with wide error bars.
- Prefer *robustness across events* over headline numbers.

---

## 11. Three methodology decisions that most affect UX and infrastructure

### Decision 1 — Publish only 1w and 2w directional forecasts; everything else is "outlook" or "alert"

**Why it matters most:**
- **UX:** The dashboard cannot show a slick "daily prediction" ticker. The primary tile is "This week's view: UP MODERATE (confidence 0.62)". This is less exciting but honest.
- **Infra:** The pipeline runs at a weekly cadence for the main forecast, event-triggered for alerts, and monthly for seasonal outlooks. Compute costs are bounded and predictable — no daily LLM burn.
- **Contract:** Requirements must NOT commit to "daily forecasts." The team should push back if a stakeholder asks for a daily-price display.

### Decision 2 — The Event Calendar is a first-class DB table with human editors, versioning, and RBAC

**Why it matters most:**
- **UX:** There is a **Calendar Editor** view — not just a Forecast view. Curators need list, diff, and approval interfaces. This is a whole additional product surface, not a config file.
- **Infra:** Postgres schema (see §4.1), migration policy, audit trail, and RBAC. The calendar is queried on every forecast run and drives Layer A rules; its performance and correctness are critical-path.
- **Ops:** A human-in-the-loop workflow (weekly review, quarterly retune) with assigned owners must be baked into the operating model, not an afterthought.

### Decision 3 — Every forecast is a JSON object with a mandatory evidence array of fact-store IDs, and the UI is evidence-first

**Why it matters most:**
- **UX:** The forecast card MUST expose the evidence chain — dated facts, tiered sources, and the specific rules that fired. This is the product's real value and its trust anchor. "Forecast without evidence" is not a valid state in the UI.
- **Infra:** Fact IDs must be stable, addressable, and versioned. The fact-store schema, the forecast-store schema, and the UI templating are tightly coupled by this contract. Changing any one requires coordinated migration.
- **Model contract:** The LLM output schema is strict — if the model returns a forecast without cited fact IDs, the pipeline rejects it and retries. This is a non-negotiable output validation, enforced in code.

---

## References

¹ Isengildina-Massa, O., MacDonald, S., Xie, R. et al. Evaluations of USDA WASDE forecast calibration. Virginia Tech AAEC department reports (accessed 2026-07). https://aaec.vt.edu/people/faculty/Isengildina_Olga/report/price_forecasts.html
² "Multi-Scale Forecasting of Natural Rubber Prices Using a VMD-Hybrid BiLSTM-Transformer Framework." Preprints, 2026-03 (202603.2461). Directional accuracy 67.1% on 237-obs test set.
³ "The Promise of Time-Series Foundation Models for Agricultural Forecasting." arXiv:2601.06371, 2026.
⁴ "Hybrid modeling approaches for agricultural commodity prices using CEEMDAN and time delay neural networks." *Nature Scientific Reports*, 2024. https://www.nature.com/articles/s41598-024-74503-4
⁵ "Integrating Modelling and Expert Knowledge for Evaluating Current and Future Scenario of Large Cardamom Crop in Eastern Nepal." *Agronomy* 9(9):481, MDPI, 2019. https://www.mdpi.com/2073-4395/9/9/481
⁶ Ye et al. "Bridging the Last Mile of Time Series Forecasting with LLM Agents." arXiv:2606.02497, 2026.
⁷ Yu et al. "Time Series Augmented Generation for Financial Applications" (TSAG). arXiv:2604.19633, 2026.
⁸ Guo et al. "Forecasting Commodity Price Shocks Using Temporal and Semantic Fusion of Prices Signals and Agentic Generative AI Extracted Economic News." arXiv:2508.06497, 2025.
⁹ "India bars entry of ginger from Nepal." *Kathmandu Post*, 2016-01-09. https://kathmandupost.com/money/2016/01/09/india-bars-entry-of-ginger-from-nepal
¹⁰ "Ginger farmers in peril, fail to diversify exports." *Kathmandu Post*, 2017-06-19.
¹¹ "Ginger farmers breathe sigh of relief after India lifts ban." *Kathmandu Post*, 2018-02-07.
¹² "Ginger exports to India back on track, for now." *Kathmandu Post*, 2017-07-22.
¹³ "India imposes GST on Nepali ginger." *Kathmandup Post*, 2017-10-15.
¹⁴ "India removes tax on Nepali ginger exports." *Kathmandu Post*, 2017-10-29.
¹⁵ "Large cardamom prices soar amid Ramadan demand." *Kathmandu Post*, 2024-12-31.
¹⁶ "Nepali ginger farmers face plunging prices as virus hits export trade." *Kathmandu Post*, 2020-07-07.
¹⁷ "Ginger farmers face hard times after market crashes." *Kathmandu Post*, 2022-02-15.
¹⁸ "Ginger prices soar on low output in India." *Kathmandu Post*, 2023-07-03.
¹⁹ "Cardamom price." *Nepali Times*, 2025-08-20.
²⁰ "Calls mount to diversify Nepal's cardamom export market as shipments soar." *Kathmandu Post*, 2025-12-27.
²¹ "Nepal earns record billions from large cardamom exports." Asia News Network / Kathmandu Post, 2026-06-23.
²² "Multi-step commodity forecasts using deep learning." *Agricultural Finance Review* / Emerald, 2024. https://www.emerald.com/insight/content/doi/10.1108/afr-08-2023-0105/full/html
²³ "Kalimati Vegetable Price Index Forecasting with a Momentum Corrected Online Stacking Ensemble." arXiv:2605.30720, 2026.
²⁴ "Growth instability index, and decomposition effect on production of large cardamom in Nepal." *Agriculture & Food Security*, Springer, 2024. https://link.springer.com/article/10.1186/s40066-023-00456-y

---

*End of Track 4 deliverable. Awaiting review before proceeding to Application Design.*
