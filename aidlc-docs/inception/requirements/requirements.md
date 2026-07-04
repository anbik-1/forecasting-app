# Requirements Document — Nepal Cash-Crop Price Forecasting Agent System (himalayan-arb)

**Version:** 1.0 (draft for approval)
**Date:** 2026-07-03
**Author:** Principal Solution Architect (synthesis of Tracks 1–4)
**Status:** Awaiting user approval before Application Design
**Source research:** `aidlc-docs/inception/research/01-market-analysis.md`, `02-data-sources.md`, `03-architecture.md`, `04-forecasting-methodology.md`

---

## 1. Executive Summary

**What the system does.** `himalayan-arb` is a single-operator agentic price-forecasting system for three Nepal cash crops — Large Cardamom (*Amomum subulatum* / Alaichi), Ginger (*Zingiber officinale* / Aduwa), and Broom Grass (*Thysanolaena maxima* / Amriso / Kucho) — that continuously ingests price, trade, policy, and news signals from a curated Source Registry, extracts structured facts with LLM tool-calls, reconciles conflicts, and publishes evidence-linked directional forecasts on 1-week and 2-week horizons. Every forecast is backed by a mandatory array of dated, cited fact-store IDs; there are no "black-box" outputs. Human review gates all high-impact forecasts before publication.

**Realistic accuracy targets (honest).** 58–68% directional hit-rate on 1-week horizons for anchor grades (Cardamom Bold, Ginger Dried A), vs a 45–55% seasonal-naive baseline; 65–78% precision on event-conditional shock alerts (border/quarantine, Ramadan lead-up, India production shortfall). The system explicitly rejects the user's aspirational "~95% accuracy" target as literature-inconsistent — even USDA WASDE, the world's best-resourced ag forecaster, is not calibrated at the 95% level on liquid US commodities [Ref 04-§10.1]. Trust in the system is anchored in *traceability of evidence*, not in a headline hit-rate number.

**Primary user & use case.** One solo arbitrage trader — the operator — using the system to time buy/sell decisions across the Nepal → India cross-border cardamom / ginger / broom-grass trade, and to receive early warnings on India-side border/quarantine actions that historically caused 60–90% price crashes (2016 ginger ban, 2020 COVID border halt) [Ref 01-§2.5]. The operator is also the analyst and admin at MVP — no multi-user auth.

**Explicitly OUT of scope (MVP).** (a) Automated order execution or trading — every action is human-gated. (b) Mobile app — dashboard is browser-only Streamlit. (c) Multi-user auth / role-splitting beyond a single operator. (d) Commodities other than the three above. (e) Non-Nepal-origin commodity data (India-side signals are ingested only as exogenous features driving Nepal prices). (f) Daily-price point forecasts — the system publishes direction+magnitude-band+confidence only. (g) Forecasts on horizons ≥ 3 months (published only as narrative "seasonal outlook", never as directional calls) [Ref 04-§1.2].

---

## 2. Business Context & Market Reality

### 2.1 Why Nepal is a price-taker

Nepal exports ~99% of its Large Cardamom, >98% of its Ginger, and effectively 100% of its Broom Grass to a single buyer country: India [Ref 01-Exec-Summary-1]. Bangladesh volumes dried up around FY 2021/22 for broom grass; Pakistan/Gulf demand transmits *through* Indian re-exporter intermediaries (Delhi Khari Baoli, Amritsar), not directly [Ref 01-§1.2]. Consequence: "India buying behaviour" — DGFT circulars, plant-quarantine actions at Kakarvitta/Panitanki/Nepalgunj, Indian domestic production, and Indian intermediary re-export policy — is the dominant exogenous driver, not diffuse global spice-market variables.

### 2.2 Informal-trade share

No cited quantitative estimate of the informal-trade share was found for any of the three commodities [Ref 01-§5.3]. Strong circumstantial evidence exists that the informal share is material: (a) a documented 3–4× farmgate-to-cross-border markup for ginger, with much of the intermediary flow undeclared [Ref 01-§2.2]; (b) a ~10× gap between Nepal Broom Association's production estimate (180,000 t/yr) and Department of Customs' formal export record (~13,500 t/yr) [Ref 01-§3.1]; (c) trader price discovery happens primarily in WhatsApp groups that no public system can access [Ref 02-§7]. The system MUST acknowledge this blind-spot in confidence scoring rather than paper over it.

### 2.3 Grade complexity

- **Cardamom Nepal-side (verified):** Bold, Jumbo Jet, Ordinary — 3 grades quoted by FLCEN [Ref 01-§1.3].
- **Cardamom India-side (verified):** Badadana ("big grain"), Chotadana ("small grain") — Spices Board auction grades at Singtam/Gangtok/Siliguri [Ref 01-§1.3].
- **User spec was wrong on 2 grades:** "SD" cardamom grade is unverified in any primary source; "AGEB / super-bold" are Small Green Cardamom (Kerala, *Elettaria cardamomum*) grades and do NOT apply to Nepali large cardamom (*Amomum subulatum*) — a species confusion baked into the spec [Ref 01-§1.3]. The requirements below correct this.
- **Ginger:** No formal Nepal-side grading in daily trade; only Fresh vs Dried (Sutho) distinction. Size-based sorting happens at India-side Naxalbari processors post-crossing [Ref 01-§2.3].
- **Broom Grass:** No formal grading system exists in market practice. Traders assess visually (panicle length, colour, freshness) [Ref 01-§3.3].

### 2.4 Single-buyer dependence on India — historical evidence

Every documented ginger price crash in the last 12 years traces to India-side border action, not weather: Jan-2016 Nepalgunj informal block, Jul-2017 two-week halt, Oct-2017 GST whipsaw, Jun–Jul-2020 Panitanki closures [Ref 01-§2.5, Ref 04-§5.1]. The 2016–17 ginger collapse (Rs 170/kg → Rs 10–15/kg, ~90% decline) is the single most instructive precedent for the system's shock-detection design.

### 2.5 Top 5 price drivers, ranked (cross-commodity)

| Rank | Driver | Evidence | Commodities most affected |
|------|--------|----------|---------------------------|
| 1 | India domestic production (Sikkim/Kerala/Karnataka/NE India) | 2016 & 2023 ginger swings; 2014 & 2016 cardamom highs traced to Sikkim disease | All three |
| 2 | India-side border/quarantine discretion (Kakarvitta, Panitanki, Nepalgunj) | 2016 Nepalgunj block; 2017 halt; 2020 COVID halts | Ginger primarily; broom grass and cardamom secondarily |
| 3 | Ramadan / Gulf festival demand (via Indian re-exporters to Pakistan/Gulf) | 2024, 2025, 2026 cardamom Q4-of-FY surges all Ramadan-timed | Cardamom (dominant); minor for others |
| 4 | Nepal-side yield disease / drought (multi-year lag for cardamom, in-year for ginger) | 2023 cardamom drought/pest → 2024 price surge; ginger rhizome rot cycles | Cardamom (12+ month lag); ginger (in-season) |
| 5 | Perishability & storage regime | Fresh ginger unstorable → forces harvest-time selling; cardamom 12+ month storage → hoarding a real driver | Ginger (perishable), cardamom (storable), broom grass (must sell in-year) |

### 2.6 Historical shocks the system MUST recognize

The backtest harness (see FR-BT-*) MUST replay the 12 events below (from Ref 04-§5.1) as its acceptance criteria:

| # | Date | Event | Commodity |
|---|------|-------|-----------|
| E1 | 2016-01-09 | India bars entry of Nepali ginger at Nepalgunj | Ginger |
| E2 | 2016–17 (rolling) | Ginger sustained collapse Rs 170 → Rs 10–15/kg | Ginger |
| E3 | 2017-07-08 to 07-22 | India halts Nepali ginger for 2 weeks | Ginger |
| E4 | 2017-10-15 → 10-29 | India 5% GST on Nepali ginger imposed then removed (whipsaw) | Ginger |
| E5 | 2018 (calendar year) | Cardamom collapse from Rs 3,000 (2016 peak) → Rs 850 (-72%) | Cardamom |
| E6 | 2020-07-07 | COVID border/export crisis, ginger -60% | Ginger |
| E7 | 2022-07 | Cardamom multi-year trough Rs 700/kg | Cardamom |
| E8 | 2022-02-15 | Palpa ginger production 95% plunge reported | Ginger |
| E9 | 2023-07-03 | Nepal ginger price surge to Rs 240–250/kg on India shortfall | Ginger |
| E10 | 2024-12 → 2025-03 | Pre-Ramadan cardamom demand surge | Cardamom |
| E11 | 2025-08-20 | Cardamom Rs 2,350/kg at Birtamode, 7-year high | Cardamom |
| E12 | 2025-12 → 2026-06 | Record Rs 12.01 bn cardamom exports (FY 2025/26 first 11 months) | Cardamom |

**Note:** Broom Grass has no dated single-event shocks documented in the last 10 years [Ref 01-§3.5] — the backtest for Amriso is a seasonal-outlook accuracy test, not an event-shock test.

---

## 3. Personas & Stakeholders

### 3.1 Primary — Solo Arbitrage Trader (the Operator)

- **Goals:** Time buy/sell decisions across Nepal → India cross-border trade; get 24-hour lead on India-side policy/quarantine shocks; validate arbitrage opportunities with dated evidence before committing capital.
- **Key decisions made with the system:** (a) Should I buy Bold cardamom at Birtamod this week? (b) Should I hold ginger inventory past this week, or offload now? (c) Is Kakarvitta about to close? (d) Is the pre-Ramadan cardamom surge starting?
- **Needed views:** Forecast card (per commodity × grade × horizon with confidence + evidence chain); event calendar; source drill-down; conflicts panel; alert stream on phone.
- **Skill assumption:** Comfortable with Streamlit / basic SQL / reading JSON; NOT a software engineer.

### 3.2 Secondary — Analyst / Data Reviewer

- May be the same person as the Operator at MVP.
- **Goals:** Audit ingestion quality, resolve reconciliation conflicts, curate the Event Calendar, review low-confidence forecasts before human-approval gate.
- **Key decisions:** (a) Is this fact valid or a reporter-repeated-old-price? (b) Is this a real event or a cascade of one source? (c) Should this forecast be published or held?
- **Needed views:** Conflict resolution queue; fact-store search with source drill-down; event calendar editor (list / diff / approve); ingestion-run health.

### 3.3 Tertiary — Admin (System Operator)

- Same person as Operator at MVP.
- **Goals:** Keep the system running; add/remove data sources; rotate secrets; monitor cost.
- **Key decisions:** (a) Is a source stale — retire it? (b) Is LLM cost spiking — throttle? (c) Is the pipeline healthy?
- **Needed views:** Source registry management; ingestion-run status + logs; LLM cost dashboard; alerting config.

---

## 4. Functional Requirements

Each FR is numbered, atomic, testable, and traced to at least one research doc. The Traceability Matrix (§13) is the appendix.

### 4.1 Ingestion (FR-ING-*)

**FR-ING-1** — The system SHALL ingest daily-cadence Large Cardamom auction prices from Spices Board India (`indianspices.com/marketing/price/domestic/daily-price-large.html`) covering markets Singtam, Gangtok, Siliguri and grades Badadana, Chotadana. **Acceptance test:** ingestion run completes ≤ 24 hours after each auction date and stores rows keyed by `(date, market, grade)` [Ref 02-§2.1].

**FR-ING-2** — The system SHALL perform a one-time backfill of the Spices Board Large Cardamom archive covering all 415 archive pages (~4,142 rows) [Ref 02-§2.1]. **Acceptance:** row count in `price_facts` for source=SpicesBoard-Large ≥ 4,000 after backfill.

**FR-ING-3** — The system SHALL ingest daily-cadence Ginger mandi prices from `data.gov.in` Agmarknet API (resource `9ef84268-…`) with authentication via a private API key. **Acceptance:** ≥ 100 Ginger mandi rows/day stored, covering at minimum Assam Hojai (border-adjacent proxy) [Ref 02-§2.3].

**FR-ING-4** — The system SHALL ingest daily Kalimati Market wholesale prices for Ginger by scraping the server-rendered homepage `kalimatimarket.gov.np` (NOT `/price` which requires headless-browser rendering at MVP) [Ref 02-§2.4]. **Acceptance:** one Ginger row/day stored with min/max/avg NPR/kg.

**FR-ING-5** — The system SHALL perform a one-time backfill of Kalimati annual Excel workbooks (2080, 2081, 2082 BS) for Ginger history [Ref 02-§2.4]. **Acceptance:** ≥ 3 years of Ginger daily rows stored after backfill.

**FR-ING-6** — The system SHALL ingest daily forex data from NRB Forex API v1 (`https://www.nrb.org.np/api/forex/v1/rates`) and store INR/NPR, USD/NPR, EUR/NPR rates [Ref 02-§2.2]. **Acceptance:** one row/day stored; peg deviation from 1.6:1 triggers an alert (FR-ALERT-4).

**FR-ING-7** — The system SHALL scrape Kathmandu Post `/money/YYYY/MM/DD/slug` articles daily (`kathmandupost.com`) filtered for keywords {"cardamom", "alaichi", "ginger", "aduwa", "broom", "amriso", "kucho", "Kakarvitta", "Panitanki", "Nepalgunj", "DGFT", "quarantine", "FLCEN"} [Ref 02-§Tier-3, Ref 04-§2 S3/S4/S7]. **Acceptance:** article headlines + URLs + full text stored in `articles` table with matched keywords tagged.

**FR-ING-8** — The system SHALL ingest Nepal Department of Customs foreign-trade Excel/PDF statistics (`customs.gov.np`) at least monthly for HS 0908.31 (cardamom), HS 0910.11/12 (ginger), and HS 1401.90 (broom grass) [Ref 02-§Tier-1]. **Acceptance:** last available fiscal-year monthly totals stored per commodity.

**FR-ING-9** — The system SHALL ingest MoALD annual "Statistics Information on Nepalese Agriculture" as a reference dataset for production/area priors [Ref 02-§Tier-1]. **Acceptance:** current fiscal year MoALD PDF stored and parsed on annual cadence.

**FR-ING-10** — The system SHALL monitor Indian DGFT notifications (`dgft.gov.in/CP/?opt=notification`) daily for any circular mentioning HS codes 0908, 0910, or 1401 [Ref 02-§Tier-1, Ref 01-§2.6]. **Acceptance:** any matching notification triggers a HIGH-priority event-calendar draft.

**FR-ING-11** — The system SHALL ingest HimalPress and Nepali Times business sections on the same cadence and keyword filter as FR-ING-7 [Ref 02-§Tier-3]. **Acceptance:** matched article stored with source-tier=3.

**FR-ING-12** — The system SHALL store every raw HTML/PDF/JSON fetch payload in S3 with a content-hashed immutable key, retained for a minimum of 24 months [Ref 03-§4.4, Ref 03-§13-Risk-2]. **Acceptance:** given any fact ID, the operator can retrieve the exact source bytes that produced it.

**FR-ING-13** — The system SHALL enforce per-domain politeness rules: ≤ 1 request per 2 seconds for Spices Board; ≤ 1 request per 5 seconds for Kalimati; ≤ 1 request per hour for Tier-3 news sites; respect `robots.txt` via `urllib.robotparser` [Ref 03-§5.4, Ref 02-§5]. **Acceptance:** rate-limit violations counter in metrics = 0 over any 24-hour window.

**FR-ING-14** — For Broom Grass (Amriso), the system SHALL ingest at annual cadence only from (a) Nepal Customs FTS export volumes, (b) MoALD production statistics, (c) news signal extraction. No daily/weekly Amriso price ingestion is required, because no such source exists [Ref 02-§0-item-5, Ref 04-§7]. **Acceptance:** Amriso `price_facts` row rate ≤ 12/year is not treated as a data-quality alert.

**FR-ING-15** — The system SHALL NOT scrape Agmarknet direct (`agmarknet.gov.in`, returns HTTP 403), Twitter/X, Facebook, or WhatsApp [Ref 02-§5, §Tier-7]. **Acceptance:** these domains are on a hard-coded denylist in the fetch layer.

### 4.2 Extraction (FR-EXT-*)

**FR-EXT-1** — The system SHALL extract structured `price_fact` records from every ingested source using an LLM tool-call (JSON schema, NOT prompted JSON) [Ref 03-§2.4]. Schema fields (minimum): `commodity`, `species` (Amomum subulatum | Zingiber officinale | Thysanolaena maxima), `grade`, `market`, `price_value`, `price_currency`, `price_unit`, `as_of_date`, `article_published_date`, `primary_source_id`, `raw_snippet_excerpt`, `extraction_confidence`. **Acceptance:** every stored `price_fact` row passes JSON-schema validation.

**FR-EXT-2** — The system SHALL disambiguate `Amomum subulatum` (Nepal large cardamom) from `Elettaria cardamomum` (Kerala small green cardamom) at extraction time. Facts mentioning Kochi, Kerala, AGEB, "small green", or MCX cardamom futures SHALL be tagged `species=elettaria_cardamomum` and MUST NOT be used as evidence for Nepal cardamom forecasts [Ref 04-§9.1]. **Acceptance:** anti-confusion unit test: feed a small-cardamom article and assert it does not surface as evidence in a Nepal cardamom forecast.

**FR-EXT-3** — The system SHALL classify every extracted event by type from the enumerated set: `{harvest, festival, policy, border, monsoon, weather_anom, disease, price_quote, trade_body_statement, production_report}` [Ref 04-§4.1]. **Acceptance:** every fact carries exactly one primary event_type; multi-type events produce one fact per type.

**FR-EXT-4** — For every `price_fact`, the system SHALL populate `as_of_date` distinct from `article_published_date`. If the source does not specify the effective date, `as_of_date` SHALL be null and `extraction_confidence` SHALL be ≤ 0.3 [Ref 04-§9.2]. **Acceptance:** any `price_fact` where `article_published_date - as_of_date > 30 days` is flagged `stale_price_suspected=true`.

**FR-EXT-5** — For every fact, the system SHALL identify the `primary_source_id` — the original claim origin, not the article that quotes it [Ref 04-§9.3]. **Acceptance:** cascade detection unit test — ingest 5 articles all quoting the same FLCEN statement, assert corroboration count = 1, not 5.

**FR-EXT-6** — The system SHALL apply the grade taxonomy reference tables (§6.4) to normalise trader grade names. Any grade name from a source that does not appear in the grade dictionary SHALL trigger a review flag (`unknown_grade_encountered`) [Ref 04-§9.6, spec §6.2]. **Acceptance:** flag surfaces in the Admin dashboard.

**FR-EXT-7** — Extraction LLM calls SHALL use Claude Haiku 4.5 (or equivalent cheap-tier model) — not the reasoning model — to control cost [Ref 03-§2.3]. **Acceptance:** LLM-call log shows `model=haiku-*` for all `phase=extract` rows.

### 4.3 Reconciliation (FR-REC-*)

**FR-REC-1** — When ≥ 2 facts for the same `(commodity, grade, market, as_of_date)` tuple disagree by > 15% on price, the system SHALL create a `conflicts` row with pointers to all disputing fact IDs and set `resolution_status='open'` [spec §5 conflicts table, Ref 04-§3.4]. **Acceptance:** unit test: insert two conflicting prices for cardamom Bold Birtamod same day → conflict row appears.

**FR-REC-2** — The reconciliation LLM (Sonnet 4.6) SHALL propose a resolution for each open conflict — either (a) accept fact A, (b) accept fact B, (c) accept both with wider bounds, or (d) reject both — with a mandatory rationale citing evidence [Ref 03-§2.3]. **Acceptance:** every `conflicts` row has an `ai_proposed_resolution` populated within 1 hour of creation.

**FR-REC-3** — Conflict resolutions above the medium-impact threshold (default: conflicts on the anchor grade of any commodity within 7 days of forecast run) SHALL require human review before being committed (`resolution_status` moves `open` → `human_approved` → `committed`) [FR-HRG-* below]. **Acceptance:** anchor-grade conflict is not auto-committed.

**FR-REC-4** — The system SHALL detect single-source cascade (N articles same day, same claim, one primary source) and cap corroboration contribution at 1 regardless of article count [Ref 04-§9.3]. **Acceptance:** cascade unit test passes.

### 4.4 Fact Store (FR-FS-*)

**FR-FS-1** — The system SHALL expose a query API (internal to LangGraph nodes and to the Streamlit UI) that supports queries by `(commodity, grade, market, as_of_date_range, tier, source_id, event_type)` [Ref 03-§4.1, Ref 04-§3.5]. **Acceptance:** every published forecast's evidence array is retrievable via this API.

**FR-FS-2** — Every `price_fact` and every `event_fact` SHALL be immutable after write (append-only ledger). Corrections are new rows with `supersedes=<old_id>`, not in-place edits [Ref 04-§5.4 immutable-ledger discipline]. **Acceptance:** database privilege audit shows no UPDATE grants on fact tables to the application role.

**FR-FS-3** — Retention: `price_facts` and `articles` SHALL be retained for at least 60 months (5 years); raw HTML snapshots in S3 for ≥ 24 months; LLM call logs for ≥ 12 months [Ref 03-§4.4]. **Acceptance:** lifecycle policies in RDS and S3 verified.

**FR-FS-4** — The fact store SHALL support point-in-time replay via `observed_at` AND `ingested_at` timestamps, both indexed. Backtest queries filter by `observed_at < D AND ingested_at < D` (strict less-than) [Ref 04-§5.2, §5.4]. **Acceptance:** leakage test: run any backtest event with `D` set to event date and confirm no facts newer than D are returned.

**FR-FS-5** — Fact IDs SHALL be stable, addressable, versioned URIs of the form `fact:{YYYY-MM-DD}:{source_slug}:{content_hash}` [Ref 04-§11 Decision 3]. **Acceptance:** given a fact ID from any historical forecast, the fact is retrievable identically 12 months later.

### 4.5 Forecasting (FR-FCST-*)

**FR-FCST-1** — The system SHALL publish forecasts as JSON objects with the following minimum schema: `{commodity, species, grade, horizon, direction ∈ {UP,FLAT,DOWN}, magnitude_band ∈ {SLIGHT,MODERATE,SHARP,CRISIS}, confidence ∈ [0,1], evidence[], structural_rules_fired[], baseline_direction, conflict_flag, reasoning, generated_at, generated_by_model, forecast_id}` [Ref 04-§1.1, §3.2]. **Acceptance:** JSON-schema validation on every published forecast.

**FR-FCST-2** — The system SHALL publish forecasts only at horizons {1-week, 2-week}. A monthly "seasonal outlook" narrative MAY be published but SHALL NOT be labeled a directional forecast. 3-month directional forecasts SHALL NOT be published [Ref 04-§1.2, §11 Decision 1]. **Acceptance:** UI has no 3-month directional tile.

**FR-FCST-3** — For Broom Grass (Amriso), the system SHALL publish ONLY seasonal outlooks (monthly cadence). No 1-week or 2-week Amriso forecasts SHALL be published [Ref 04-§1.3, §7]. **Acceptance:** Amriso forecasts in `forecasts` table have `horizon='seasonal_outlook'` only.

**FR-FCST-4** — Every published forecast SHALL carry a non-empty `evidence[]` array of ≥ 3 fact-store IDs, all with `observed_at ≤ generated_at`. Forecasts with `<3 evidence` are auto-rejected [Ref 04-§11 Decision 3, §6.1 corroboration_score floor]. **Acceptance:** validation test: forecast with 2 evidence IDs is rejected by the forecast_store write endpoint.

**FR-FCST-5** — The forecasting pipeline SHALL execute a 4-layer hybrid: (A) rule-based structural rules, (B) LLM reasoning agent, (C) seasonal-naive baseline, (D) reconciliation with conflict flag [Ref 04-§3]. **Acceptance:** every forecast row has fields populated for all four layers' outputs.

**FR-FCST-6** — If Layer A + Layer B cannot beat the Layer C seasonal-naive baseline on the trailing 90-day rolling backtest for a given `(commodity, grade, horizon)`, the system SHALL NOT publish that direction and SHALL emit FLAT with reason `system_defers_to_baseline` [Ref 04-§3.3]. **Acceptance:** flag surfaces on the forecast card.

**FR-FCST-7** — Confidence SHALL be computed as the weighted geometric mean of five subscores: `freshness_score` (0.30), `corroboration_score` (0.25), `conflict_penalty_score` (0.15), `analogue_backtest_score` (0.15), `layer_agreement_score` (0.15) [Ref 04-§6.1]. **Acceptance:** confidence formula unit test on synthetic inputs.

**FR-FCST-8** — Publishing thresholds: confidence ≥ 0.75 = HIGH badge (alert-eligible); 0.55–0.75 = MEDIUM; 0.40–0.55 = LOW; < 0.40 = do not publish direction, emit FLAT [Ref 04-§6.2]. **Acceptance:** badge tests.

**FR-FCST-9** — Freshness gate: if the most-recent Tier-1 signal for a commodity is older than the staleness threshold (Cardamom 7d, Ginger 5d, Amriso 30d), the system SHALL emit FLAT with reason `tier1_stale` [Ref 04-§7]. **Acceptance:** freshness test per commodity.

**FR-FCST-10** — Grade disaggregation SHALL use anchor-and-spread: Cardamom anchor = Bold; spreads Jumbo Jet ≈ 0.93×Bold (±3%), Ordinary ≈ 0.87×Bold (±4%). Ginger anchor = Dried A. Amriso = single ungraded line [Ref 04-§8]. **Acceptance:** derived grade forecasts have `derivation=anchor_and_spread` flag set.

**FR-FCST-11** — The reasoning-tier LLM (Sonnet 4.6 or equivalent) SHALL be prompted with the anti-confusion clause: *"Nepal's large cardamom is Amomum subulatum (black cardamom, alaichi). It is NOT small green cardamom (Elettaria)."* [Ref 04-§9.1]. **Acceptance:** prompt template unit test.

**FR-FCST-12** — Adversarial second-pass: for every forecast with confidence ≥ 0.6, the system SHALL run the LLM a second time to argue the OPPOSITE direction using the same facts; if the counter-argument is materially compelling per the reconciler, downgrade confidence by 0.15 [Ref 04-§9.4]. **Acceptance:** counter-argument stored in forecast audit trail.

### 4.6 Event Calendar (FR-EC-*)

**FR-EC-1** — The event calendar SHALL be a first-class Postgres table (see §6.3), NOT a config file [Ref 04-§11 Decision 2, §4.1]. **Acceptance:** schema exists with all fields per §6.3.

**FR-EC-2** — The event calendar SHALL be pre-populated at MVP with recurring events: cardamom harvest (Sep–Nov), ginger harvest (Nov–Feb main + Mar–May fresh), broom grass harvest (Oct–Dec), Dashain/Tihar, Diwali, Indian wedding seasons, Ramadan (T-30 lead, lunar), Hajj, Christmas export, Indian monsoon onset [Ref 04-§4.2]. **Acceptance:** ≥ 10 recurring events with `status='active'` at MVP.

**FR-EC-3** — The system SHALL support ad-hoc event entry (recurrence='one_off') for policy notices, quarantine actions, weather anomalies. Ad-hoc events are auto-drafted by the ingestion agent (from DGFT notifications, keyword-matched news) and promoted to `active` only by a human curator [Ref 04-§4.4]. **Acceptance:** ad-hoc event from a DGFT scrape appears with `status='draft'` and requires human approval.

**FR-EC-4** — Every event calendar row SHALL be versioned; edits create a new version with `supersedes=<old_id>`; historical snapshots are preserved for backtest point-in-time discipline [Ref 04-§4.1, §5.4]. **Acceptance:** rollback test.

**FR-EC-5** — The event calendar SHALL be queryable by `(active_in_window, commodity_scope, region_scope)` and is invoked on every forecast run [Ref 04-§3.5]. **Acceptance:** forecast audit trail includes list of active events at run time.

**FR-EC-6** — The Ramadan lead-time trigger (T-30 days before Ramadan start) SHALL fire annually on the correct lunar-calendar-adjusted date (~11-day backward shift per Gregorian year) [Ref 01-§Top-5-Finding-4, Ref 04-rule R-CAR-RAMADAN]. **Acceptance:** 2027 Ramadan T-30 fires on the correct date verified against Islamic calendar library.

### 4.7 Human Review Gate (FR-HRG-*)

**FR-HRG-1** — Forecasts with `confidence ≥ 0.75` (HIGH badge) SHALL require human approval before being marked `published` and before triggering downstream alerts [Ref 04-§6.2, spec §6]. **Acceptance:** a HIGH forecast in `pending_review` status is not visible to the alert channel.

**FR-HRG-2** — Forecasts with `conflict_flag=true` (Layer A vs Layer B disagreement) SHALL always require human approval regardless of confidence [Ref 04-§3.4]. **Acceptance:** conflict-flag forecast enters review queue.

**FR-HRG-3** — Ad-hoc event calendar entries created by the ingestion agent SHALL require human approval before affecting forecasts [FR-EC-3]. **Acceptance:** draft event does not fire rules until approved.

**FR-HRG-4** — Anchor-grade reconciliation conflicts within 7 days of a scheduled forecast run SHALL require human approval [FR-REC-3]. **Acceptance:** anchor-grade conflict routes to review queue.

**FR-HRG-5** — The review queue SHALL display: forecast/event/conflict payload; the evidence chain; the AI's proposed decision; timestamp; time-since-created. The reviewer SHALL be able to Approve / Reject / Edit-and-Approve within a single UI action [Ref 03-§7.2 Streamlit views]. **Acceptance:** end-to-end review interaction test.

**FR-HRG-6** — No trading action is ever automated; all execution is manual by the operator after reviewing the published forecast [spec §6, out-of-scope §12]. **Acceptance:** no order-execution code paths exist.

### 4.8 Backtest Harness (FR-BT-*)

**FR-BT-1** — The backtest harness SHALL replay the 12 historical shock events in §2.6 [Ref 04-§5.1]. **Acceptance:** for each event, a run report exists with predicted-vs-actual direction, magnitude, confidence, lead-time, and full evidence chain.

**FR-BT-2** — All backtest runs SHALL enforce strict point-in-time discipline: no fact with `observed_at ≥ event_date` OR `ingested_at ≥ event_date` may be used [Ref 04-§5.2]. **Acceptance:** leakage-diff test — running the same event with and without the time-gate must produce materially different outputs; if identical, the gate is broken.

**FR-BT-3** — Backtest rule versions SHALL be pinned to `effective_at < event_date` via rule.`effective_at` and `superseded_at` fields [Ref 04-§5.4]. **Acceptance:** rule-version query test.

**FR-BT-4** — Backtest metrics reported per run: directional_hit (bool), lead_time_days, false_positive_count, magnitude_in_band (bool), Brier_score, McNemar_p_value_vs_seasonal_naive [Ref 04-§5.3]. **Acceptance:** report file includes all six metrics per event.

**FR-BT-5** — Regression test in CI: if aggregate directional hit-rate drops by > 5 percentage points vs the last committed baseline, the build fails [Ref 04-§5.5]. **Acceptance:** CI workflow includes backtest job with pass/fail threshold.

**FR-BT-6** — Backtest reports SHALL be persisted to the `backtest_runs` table (see §6.3) with full input snapshot, model versions, and results [Ref 03-§10.1]. **Acceptance:** post-run row exists.

### 4.9 Dashboard (FR-DASH-*)

**FR-DASH-1** — The dashboard SHALL be a browser-accessible Streamlit application (single-page-app style, multi-tab) [Ref 03-§7]. **Acceptance:** dashboard loads at the configured URL.

**FR-DASH-2** — Must-have view **Forecast Timeline** — per commodity × grade: current forecast card (direction badge, magnitude, confidence, evidence chain expandable), plus historical forecasts on the same chart with confidence bands [Ref 04-§11 Decision 3, Ref 03-§7.2]. **Acceptance:** operator can drill from a headline forecast to its 3+ evidence facts to the source snapshot in S3.

**FR-DASH-3** — Must-have view **Source Drill-Down** — table of all `price_facts` filterable by `(commodity, grade, market, date_range, tier, source_id)`, with a link back to raw S3 snapshot for each row [Ref 03-§7.2]. **Acceptance:** click-through from fact → S3 payload works.

**FR-DASH-4** — Must-have view **Conflicts Panel** — list of `conflicts` rows in status `open`, `ai_proposed`, `pending_human`, with a "Resolve" action per row [FR-REC-*, Ref 03-§7.2]. **Acceptance:** operator can resolve a conflict end-to-end.

**FR-DASH-5** — Must-have view **Staleness Panel** — for each commodity, days since last Tier-1 signal, coloured red if past staleness threshold [Ref 04-§7, Ref 03-§7.2]. **Acceptance:** staleness badge updates within 1 hour of a fresh ingestion run.

**FR-DASH-6** — Must-have view **Grade View** — pivot of price by grade × market × date for each commodity, with anchor-and-spread ratios visualised [FR-FCST-10, Ref 03-§7.2]. **Acceptance:** cardamom grade-spread ratio displayed.

**FR-DASH-7** — Must-have view **Backtest Results** — table of all 12 backtest events with hit/miss, lead-time, and drill-down to per-event report [FR-BT-*]. **Acceptance:** view loads and links resolve.

**FR-DASH-8** — Must-have view **Event Calendar Editor** — list, diff, approve/reject workflow for both recurring and ad-hoc events [FR-EC-*, Ref 04-§4.4]. **Acceptance:** curator can promote a draft event to active.

**FR-DASH-9** — Must-have view **Review Queue** — items pending human approval (forecasts + conflicts + events), with single-action Approve/Reject/Edit [FR-HRG-5]. **Acceptance:** end-to-end review flow works.

**FR-DASH-10** — Dashboard access SHALL be authenticated (Cloudflare Tunnel + Access at MVP; Cognito Hosted UI at production tier) [Ref 03-§7.4]. **Acceptance:** unauthenticated request returns HTTP 401/403.

### 4.10 Alerts (FR-ALERT-*)

**FR-ALERT-1** — Alerts SHALL be delivered via Telegram Bot API (primary) with SNS→email fallback [Ref 03-§8.3]. **Acceptance:** test alert reaches operator's Telegram within 60 seconds.

**FR-ALERT-2** — **Staleness alert** — if any commodity's most-recent Tier-1 signal exceeds its staleness threshold, fire a `severity=warn` alert once per day until resolved [Ref 04-§7]. **Acceptance:** test with mocked stale data.

**FR-ALERT-3** — **Ingestion-failure alert** — if a source fails 3 consecutive scheduled runs, fire `severity=critical` [Ref 03-§8.3]. **Acceptance:** DLQ + CloudWatch alarm wired to Telegram.

**FR-ALERT-4** — **High-confidence forecast published alert** — when a forecast with `confidence ≥ 0.75` completes human review and is published, fire `severity=info` to Telegram with the forecast card link [Ref 04-§6.2]. **Acceptance:** published HIGH forecast triggers alert.

**FR-ALERT-5** — **INR/NPR peg alert** — if `abs(INR_NPR_rate/100 - 1.60) > 0.02`, fire `severity=critical` [Ref 02-§2.2, Ref 04-§9.6]. **Acceptance:** synthetic 1.65 rate triggers alert.

**FR-ALERT-6** — **DGFT-notice alert** — if a DGFT notification matching commodity HS codes is detected, fire `severity=warn` with the notification URL [FR-ING-10]. **Acceptance:** synthetic DGFT PDF triggers alert.

**FR-ALERT-7** — **LLM cost overrun alert** — if daily LLM spend exceeds $8/day (~ $240/month projected), fire `severity=warn` [Ref 03-§13-Risk-1]. **Acceptance:** synthetic spike triggers alert.

### 4.11 Admin (FR-ADMIN-*)

**FR-ADMIN-1** — The system SHALL provide a Source Registry management UI: list, add, disable, edit-frequency, view-last-run-status [Ref 03-§7.2]. **Acceptance:** admin can disable a source and its next scheduled run is skipped.

**FR-ADMIN-2** — The system SHALL provide an Event Calendar editing UI [FR-EC-*, FR-DASH-8]. **Acceptance:** curator can create, edit, retract events.

**FR-ADMIN-3** — The system SHALL provide a Human Review Actions log — audit trail of every approve/reject/edit action with `actor`, `timestamp`, `target_type`, `target_id`, `action`, `note` [Ref 03-§8.1]. **Acceptance:** log entries persist and are queryable.

**FR-ADMIN-4** — The system SHALL provide a Secrets rotation UI hook (button to trigger Secrets Manager rotation for API keys) [Ref 03-§9.1]. **Acceptance:** trigger initiates rotation.

**FR-ADMIN-5** — The system SHALL provide an LLM cost tracking view — daily / weekly / monthly spend split by model and by phase (extract vs reason vs adversarial) [Ref 03-§8.1 Langfuse]. **Acceptance:** Langfuse UI reachable from the admin dashboard.

---

## 5. Non-Functional Requirements

### 5.1 Performance & Latency

**NFR-PERF-1** — Time-to-signal after a triggering event: system SHALL surface a draft forecast or event alert within 24 hours of the triggering fact's `article_published_date` [Ref 04-§10.2 target]. **Acceptance:** measured on backtest events.

**NFR-PERF-2** — Dashboard page load: p95 ≤ 3 seconds for the Forecast Timeline view on a warm cache [Ref 03-§6].

**NFR-PERF-3** — Ingestion run duration: p95 ≤ 30 minutes for a full-Tier-1 sweep of all sources.

### 5.2 Availability

**NFR-AVAIL-1** — MVP: single-AZ RDS + single Fargate task; documented RTO ≤ 1 hour, RPO ≤ 15 minutes [Ref 03-§13-Risk-5]. Acceptable for solo operator.

**NFR-AVAIL-2** — Production-hardened tier: Multi-AZ RDS + dual Fargate tasks; RTO ≤ 15 minutes [Ref 03-§13-Risk-5].

**NFR-AVAIL-3** — External-dependency degradation: if Anthropic API is unreachable, the system SHALL fall back to Bedrock Sonnet 4.6 via env-var switch [Ref 03-§13-Risk-3]. **Acceptance:** failover test.

### 5.3 Cost Ceilings

**NFR-COST-1** — MVP total infrastructure + LLM + API cost SHALL be ≤ USD $200/month at nominal load (15 forecasts/day, 200 ingestion runs/day, 60–70% prompt-cache hit rate) [Ref 03-§0, §6.4]. **Acceptance:** first-30-day AWS + Anthropic bill under $200.

**NFR-COST-2** — Production-hardened total cost SHALL be ≤ USD $600/month [Ref 03-§0].

**NFR-COST-3** — Hard token-budget per forecast run: 40,000 total input+output tokens; run aborts and emits FLAT with reason `token_budget_exceeded` if hit [Ref 03-§13-Risk-1]. **Acceptance:** budget-abort unit test.

**NFR-COST-4** — LLM cost per trace SHALL be tracked in Langfuse with alerts (FR-ALERT-7) [Ref 03-§8.1].

### 5.4 Rate-Limit Politeness

**NFR-RATE-1** — Per FR-ING-13, per-domain rate limits SHALL be enforced via `aiolimiter` [Ref 03-§5.4].

**NFR-RATE-2** — User-Agent SHALL identify the system and include a truthful contact email on every outbound request [Ref 02-§5, Ref 03-§5.4].

**NFR-RATE-3** — `robots.txt` SHALL be respected via `urllib.robotparser` for all Tier-3 news sites [Ref 02-§5].

### 5.5 Data Retention

Covered by FR-FS-3.

### 5.6 Security

**NFR-SEC-1** — All API keys (Anthropic, Tavily, Voyage, Telegram, Cognito) SHALL be stored in AWS Secrets Manager, never in code or ECR images [Ref 03-§9].

**NFR-SEC-2** — The system SHALL NOT store PII of any kind; the only human data is the single operator's authentication identity managed by Cloudflare Access or Cognito [Ref 03-§7.4]. **Acceptance:** PII-scanner unit test on schemas.

**NFR-SEC-3** — Dashboard access SHALL be authenticated (FR-DASH-10).

**NFR-SEC-4** — RDS SHALL be in a private subnet with no public endpoint; Fargate SG is the only allowed ingress [Ref 03-§6.2]. **Acceptance:** VPC-config audit.

**NFR-SEC-5** — All secrets access SHALL be audited via CloudTrail [Ref 03-§9.1].

**NFR-SEC-6** — Outbound network traffic SHALL be restricted to the specific external hosts in the Source Registry + Anthropic API + Tavily API + AWS service endpoints [Ref 03-§6.4].

### 5.7 Observability

**NFR-OBS-1** — Every LLM call SHALL be logged to Langfuse with `trace_id`, `model`, `input_tokens`, `output_tokens`, `cache_tokens`, `cost_usd`, `latency_ms`, `phase`, `prompt_template_version` [Ref 03-§8.1].

**NFR-OBS-2** — Every forecast SHALL have a full audit trail retrievable by `forecast_id`: input facts, active events, rules fired, LLM prompts, LLM outputs, reconciliation decisions, human approvals [Ref 04-§11 Decision 3, Ref 03-§8.1].

**NFR-OBS-3** — Every ingestion run SHALL be logged to `ingestion_runs` (§6.3) with `source_id`, `started_at`, `finished_at`, `status`, `rows_ingested`, `bytes_fetched`, `errors[]`.

**NFR-OBS-4** — CloudWatch metrics SHALL be published for: LLM-cost-per-day, ingestion-success-rate, DLQ-depth, forecast-publish-rate, review-queue-depth [Ref 03-§8].

### 5.8 Maintainability

**NFR-MAINT-1** — The system SHALL be operable by one part-time solo operator (spec §6). **Acceptance:** documented ops runbook fits on ≤ 5 pages.

**NFR-MAINT-2** — All infrastructure SHALL be IaC via AWS CDK v2 Python — no click-ops [Ref 03-§10.2]. **Acceptance:** cold-recreate stack in a fresh account succeeds from `cdk deploy` in ≤ 30 minutes.

**NFR-MAINT-3** — Deploys SHALL be push-to-`main` via GitHub Actions with OIDC-based AWS auth (no static keys) [Ref 03-§10.3].

**NFR-MAINT-4** — Source-registry additions SHALL be a database row plus a source-adapter class, not a redeploy [Ref 03-§10.1]. **Acceptance:** add new news source without container rebuild.

**NFR-MAINT-5** — Python 3.12; LangGraph 0.6.11; Anthropic SDK ≥ 0.60; Postgres 16; pgvector 0.8.x; pg_partman 5.x; Streamlit 1.4x; Langfuse 3.x; Playwright 1.51+ (chromium only); CDK v2 Python; Fargate platform 1.4 [Ref 03-§14].

### 5.9 Legal / ToS Compliance

Covered as constraint in §9 below.

---

## 6. Data Model Requirements

### 6.1 Confirmed core tables (from user spec, refined)

**`price_facts`** — every extracted price observation.
```
price_fact_id     UUID PRIMARY KEY
commodity         crop_enum NOT NULL     -- 'large_cardamom' | 'ginger' | 'broom_grass'
species           text NOT NULL          -- 'amomum_subulatum' | 'zingiber_officinale' | 'thysanolaena_maxima' | 'elettaria_cardamomum' (rejected)
grade             text                   -- FK grade_taxonomy.grade_code, NULL for ungraded
market            text NOT NULL          -- e.g. 'Birtamod', 'Siliguri', 'Singtam'
market_country    char(2) NOT NULL       -- 'NP' | 'IN'
price_value       numeric(12,2) NOT NULL
price_currency    char(3) NOT NULL       -- 'NPR' | 'INR' | 'USD'
price_unit        text NOT NULL          -- 'kg' | 'quintal' | 'maund' | 'mann'
as_of_date        date                   -- NULLABLE per FR-EXT-4
article_published_date date
primary_source_id integer REFERENCES sources_registry(source_id)
raw_snippet       text
extraction_confidence numeric(3,2)
stale_price_suspected boolean DEFAULT false
observed_at       timestamptz NOT NULL
ingested_at       timestamptz NOT NULL DEFAULT now()
supersedes        UUID REFERENCES price_facts(price_fact_id)   -- for corrections
raw_snapshot_s3   text                   -- s3:// URI to raw HTML/PDF
PARTITION BY RANGE (observed_at)         -- monthly partitions via pg_partman
```

**`conflicts`** — reconciliation-detected disagreements.
```
conflict_id            UUID PRIMARY KEY
commodity              crop_enum NOT NULL
grade                  text
market                 text
as_of_date             date NOT NULL
disputing_fact_ids     UUID[] NOT NULL           -- ≥ 2
price_range_min        numeric(12,2)
price_range_max        numeric(12,2)
divergence_pct         numeric(5,2)
ai_proposed_resolution jsonb                     -- {action, chosen_fact_id, rationale}
resolution_status      text NOT NULL             -- 'open' | 'ai_proposed' | 'pending_human' | 'human_approved' | 'committed' | 'rejected'
resolved_by            text                      -- operator id or 'ai:<model>'
resolved_at            timestamptz
created_at             timestamptz DEFAULT now()
```

**`forecasts`** — published forecast records (JSON contract per FR-FCST-1).
```
forecast_id            UUID PRIMARY KEY
commodity              crop_enum NOT NULL
species                text NOT NULL
grade                  text
horizon                text NOT NULL             -- '1w' | '2w' | 'seasonal_outlook'
direction              text NOT NULL             -- 'UP' | 'FLAT' | 'DOWN'
magnitude_band         text NOT NULL             -- 'SLIGHT'|'MODERATE'|'SHARP'|'CRISIS'
confidence             numeric(3,2) NOT NULL
badge                  text NOT NULL             -- 'HIGH' | 'MEDIUM' | 'LOW' | 'DEFERRED'
evidence_fact_ids      UUID[] NOT NULL           -- ≥ 3 per FR-FCST-4
structural_rules_fired text[]
layer_a_output         jsonb
layer_b_output         jsonb
layer_c_baseline       jsonb
layer_d_reconciled     jsonb
conflict_flag          boolean NOT NULL DEFAULT false
adversarial_pass       jsonb
reasoning              text NOT NULL
generated_at           timestamptz NOT NULL
generated_by_model     text NOT NULL             -- 'claude-sonnet-4-6'
review_status          text NOT NULL             -- 'auto_published' | 'pending_review' | 'human_approved' | 'rejected'
reviewed_by            text
reviewed_at            timestamptz
suppressed_reason      text                      -- e.g. 'tier1_stale', 'system_defers_to_baseline', 'token_budget_exceeded'
```

### 6.2 New tables surfaced by research

**`event_calendar`** — first-class table per FR-EC-1 [Ref 04-§4.1]. Full schema in track 4 §4.1; adopted verbatim.

**`sources_registry`** — one row per external data source.
```
source_id       serial PRIMARY KEY
source_name     text NOT NULL UNIQUE
source_url      text NOT NULL
source_tier     smallint NOT NULL         -- 1..5 per Ref 02
source_type     text NOT NULL             -- 'html_scrape'|'json_api'|'excel_dl'|'pdf_dl'|'rss'
commodities     text[] NOT NULL
country         char(2) NOT NULL
poll_frequency  text NOT NULL             -- '15min'|'1h'|'daily'|'weekly'|'monthly'|'annual'|'event'
rate_limit_rps  numeric
robots_txt_ok   boolean DEFAULT true
criticality     text NOT NULL             -- 'critical'|'important'|'nice_to_have' (§7)
enabled         boolean DEFAULT true
last_success_at timestamptz
last_error      text
notes           text
```

**`ingestion_runs`** — one row per scheduled/ad-hoc ingestion attempt.
```
run_id           UUID PRIMARY KEY
source_id        int REFERENCES sources_registry
started_at       timestamptz
finished_at      timestamptz
status           text          -- 'success'|'partial'|'failed'|'skipped'
rows_ingested    int
bytes_fetched    bigint
error_message    text
raw_snapshot_s3  text
```

**`llm_calls`** — one row per LLM invocation (mirrored to Langfuse but persisted for cost audit).
```
call_id                UUID PRIMARY KEY
trace_id               text NOT NULL
model                  text NOT NULL             -- 'claude-sonnet-4-6' | 'claude-haiku-4-5'
phase                  text NOT NULL             -- 'extract'|'reconcile'|'reason'|'adversarial'
prompt_template_version text NOT NULL
input_tokens           int NOT NULL
output_tokens          int NOT NULL
cache_read_tokens      int
cache_creation_tokens  int
cost_usd               numeric(10,6) NOT NULL
latency_ms             int
called_at              timestamptz NOT NULL
called_by_run_id       UUID                       -- forecasting run or ingestion run
```

**`backtest_runs`** — output of FR-BT-*.
```
backtest_run_id UUID PRIMARY KEY
event_id        text NOT NULL             -- 'E1'..'E12'
event_date      date NOT NULL
commodity       crop_enum NOT NULL
predicted_direction     text
predicted_magnitude     text
predicted_confidence    numeric
actual_direction        text
actual_magnitude        text
lead_time_days          int
directional_hit         boolean
magnitude_in_band       boolean
brier_score             numeric
mcnemar_p_value         numeric
model_versions          jsonb           -- {rule_set_hash, layer_b_model, prompt_template_version}
run_at                  timestamptz NOT NULL
report_s3               text
```

### 6.3 Grade Taxonomy reference table

```
grade_taxonomy
--------------
grade_code       text PRIMARY KEY   -- 'CARD_BOLD','CARD_JUMBO','CARD_ORDINARY','CARD_BADADANA','CARD_CHOTADANA','GIN_FRESH','GIN_DRIED_A','GIN_DRIED_B','AMR_UNGRADED'
commodity        crop_enum NOT NULL
grade_name       text NOT NULL
country          char(2) NOT NULL     -- 'NP' or 'IN' (where the grade name is used)
anchor           boolean DEFAULT false  -- true for the per-commodity anchor grade
spread_ratio     numeric(4,3)          -- e.g. 0.930 for JUMBO relative to BOLD
spread_sigma     numeric(4,3)          -- ± tolerance
effective_from   date NOT NULL
effective_to     date
notes            text
```

Initial rows (v0):

| grade_code | commodity | grade_name | country | anchor | spread_ratio | spread_sigma |
|---|---|---|---|---|---|---|
| CARD_BOLD | large_cardamom | Bold | NP | true | 1.000 | 0.000 |
| CARD_JUMBO | large_cardamom | Jumbo Jet | NP | false | 0.930 | 0.030 |
| CARD_ORDINARY | large_cardamom | Ordinary | NP | false | 0.870 | 0.040 |
| CARD_BADADANA | large_cardamom | Badadana | IN | false | — | — |
| CARD_CHOTADANA | large_cardamom | Chotadana | IN | false | — | — |
| GIN_FRESH | ginger | Fresh (Kacho Aduwa) | NP | false | — | — |
| GIN_DRIED_A | ginger | Dried A / Sutho | NP | true | 1.000 | 0.000 |
| AMR_UNGRADED | broom_grass | Ungraded | NP | true | 1.000 | 0.000 |

**Reference-integrity rule (FR-EXT-6):** any grade string from a source that does not resolve to a `grade_code` triggers an `unknown_grade_encountered` review flag — the system does NOT silently ingest unknown grades.

### 6.4 Data-model amendments to the user spec

- User spec's cardamom grades "Jumbo Jet / SD / Ordinary" corrected to **"Bold / Jumbo Jet / Ordinary"** per Ref 01-§1.3 verified FLCEN taxonomy.
- User spec's "Super-bold / AGEB / 8mm / 7mm" REMOVED as inapplicable species (small green cardamom, *Elettaria*), per Ref 01-§1.3.
- User spec's `price_facts` extended with `species`, `market_country`, `article_published_date`, `stale_price_suspected`, `raw_snapshot_s3`, `supersedes`, `ingested_at` per FR-EXT-* and FR-FS-*.

### 6.5 Contradiction notes across research tracks

None of the four research tracks contradict each other on data-model fundamentals. Minor points where tracks left decisions open, resolved here:

- **Cardamom Nepal share of global production**: Track 1 reports 52% (KP Jun 2026) vs 68% (KP Dec 2025) from FLCEN. Resolution: use 52% for MVP as it is consistent with academic sources; flag as an "estimated" number in dashboard tooltips [Ref 01-§5.2].
- **Broom grass production**: Track 1 flags 180,000 t/yr association estimate vs ~14,000 t/yr customs data. Resolution: the requirements do NOT commit to either number; the fact-store stores both with source attribution and the dashboard shows both side-by-side [Ref 01-§3.1, Ref 02-§7]. This is the largest unresolved market-facts uncertainty and MUST be surfaced to the operator, not resolved silently.
- **AgentCore vs LangGraph**: Track 3 defers AgentCore to Month 3+. Requirements commit to LangGraph 0.6.11 for MVP; migration is a future non-functional consideration [Ref 03-§1.2, §12.4].

---

## 7. External Dependencies

Criticality levels: **Critical** (system does not function without it) / **Important** (major degradation if lost) / **Nice-to-have** (marginal impact).

| Dependency | Criticality | What it provides | Fallback plan if it dies |
|---|---|---|---|
| Spices Board India (`indianspices.com`) | **Critical** | Only public daily-price feed for Large Cardamom (Singtam/Gangtok/Siliguri × Badadana/Chotadana) [Ref 02-§2.1] | No alternative source exists. If lost, Cardamom forecasting degrades to news-signal-only mode with confidence capped at 0.4. Escalate to trade-body contacts (FLCEN) for manual weekly quotes. |
| `data.gov.in` Agmarknet API | **Critical** | Daily Ginger mandi prices (Assam Hojai + others) [Ref 02-§2.3] | Fall back to Kalimati-only Ginger series (Nepal-side wholesale); confidence capped at 0.5 for Ginger forecasts. |
| Kalimati Market (`kalimatimarket.gov.np`) | **Critical** | Daily Ginger Nepal-side wholesale prices; only Nepal wholesale source [Ref 02-§2.4] | Ramropatro mirror (Tier-5) with 1-day lag [Ref 02-§Tier-5]; capped confidence 0.4. |
| NRB Forex API (`nrb.org.np`) | **Important** | Daily INR/NPR peg confirmation, USD/EUR rates [Ref 02-§2.2] | Manual daily read from XE or wise.com; INR-NPR is a peg so a static constant of 1.60 is a defensible fallback until peg-change alert fires. |
| Anthropic API (Claude Sonnet 4.6 + Haiku 4.5) | **Critical** | Reasoning, extraction, reconciliation LLMs [Ref 03-§2] | Env-var switch to AWS Bedrock Claude endpoints — same models, per-token identical pricing [Ref 03-§13-Risk-3]. |
| AWS (RDS, Fargate, S3, SQS, EventBridge, Secrets Manager) | **Critical** | Entire compute + data plane | No fallback; a full-region AWS outage stops the system. Cross-region DR not in MVP scope. |
| Tavily API | **Important** | Deterministic ingestion-time web search [Ref 03-§3.1] | Anthropic native `web_search_20260318` tool is the substitute (higher $/query but always available with Anthropic API). |
| Voyage AI (voyage-3-lite embeddings) | **Important** | pgvector article-chunk embeddings [Ref 03-§4.3] | Fallback: Amazon Titan Text Embeddings V2 via Bedrock — one config change [Ref 03-§4.3]. |
| Kathmandu Post, HimalPress, Nepali Times, Rising Nepal | **Important** | Tier-3 news signals for events, trader quotes, policy narrative [Ref 02-§Tier-3] | Any single outlet dying is absorbed by the others; multi-source redundancy is the design. |
| DGFT (`dgft.gov.in`) | **Important** | India export/import policy notifications [Ref 02-§Tier-1] | Manual monitoring by operator; Kathmandu Post typically covers major DGFT actions within 24–48 h. |
| Nepal DoC (`customs.gov.np`) | **Important** | Monthly/quarterly export volume data | MoALD annual stats (lagging but authoritative); no daily fallback needed. |
| MoALD (`moald.gov.np`) | Nice-to-have | Annual production/area priors | Academic sources (ResearchGate, FAO) as static priors. |
| Telegram Bot API | **Important** | Alert delivery [Ref 03-§8.3] | SNS email fallback baked into alert layer (FR-ALERT-1). |
| Cloudflare Tunnel + Access | **Important** | MVP auth ingress [Ref 03-§7.4] | Cognito Hosted UI at production tier. |
| Langfuse (self-hosted) | Nice-to-have | LLM observability | Fall back to Langfuse Cloud Hobby free tier (50k events/month) [Ref 03-§8.1]. |
| GitHub Actions | **Important** | CI/CD [Ref 03-§10.3] | Manual `cdk deploy` from operator's Cloud9 if GitHub is down. |
| TEPC (`tepc.gov.np`) | Nice-to-have | Nepal export statistics (unreachable at research time) [Ref 02-§Tier-1] | Nepal DoC covers the same data. |
| e-NAM (`enam.gov.in`) | Nice-to-have | Higher-resolution India auction data | Agmarknet is the authoritative substitute [Ref 02-§Tier-1]. |
| Twitter/X, Facebook, WhatsApp | **Not adopted** | (Trader chatter — inaccessible) | Explicitly out of scope; operator maintains a manual notes tab [Ref 02-§Tier-7]. |

---

## 8. Assumptions

Every assumption is paired with a detection mechanism — how the system would notice if the assumption becomes false.

| # | Assumption | Detection if wrong |
|---|-----------|---------------------|
| A1 | INR/NPR remains pegged near 1 INR ≈ 1.60 NPR [Ref 02-§2.2] | FR-ALERT-5 fires when `abs(rate - 1.60) > 0.02`. |
| A2 | Spices Board India will continue publishing daily large-cardamom auction prices [Ref 02-§2.1] | Staleness alert (FR-ALERT-2) fires within 7 days of source going dark. |
| A3 | India remains the >98% single-buyer market for all three commodities [Ref 01-§Exec-Summary-1] | Nepal DoC export tables (FR-ING-8) show export destination shares; if India share drops below 90% for 2 consecutive quarters, operator is notified via dashboard flag. |
| A4 | Ramadan continues to drive H4 fiscal-year cardamom price surges [Ref 01-§1.4, Ref 04-rule R-CAR-RAMADAN] | Backtest annual rerun (FR-BT-*); if the Ramadan rule's contribution to hit-rate drops below 60% for 2 consecutive years, `regime_shift_suspected` flag fires. |
| A5 | Kakarvitta remains the dominant cardamom/ginger/amriso export corridor [Ref 01-§Cross-Cutting-4.2] | Monthly DoC data by checkpoint; if Kakarvitta share drops below 60% of cardamom volume, notify. |
| A6 | Anthropic pricing remains within ±20% of Sonnet 4.6 $3/$15 per MTok, Haiku 4.5 $1/$5 per MTok [Ref 03-§2.1] | Monthly cost review; NFR-COST-1 alert triggers first. |
| A7 | Formal-vs-informal trade ratios do not radically shift (i.e., customs data trend remains a usable proxy for market direction) [Ref 01-§5.3] | Nepal Broom Association production estimate vs DoC-recorded exports — persistent widening triggers a review flag. |
| A8 | No new Nepal-side daily-price feed emerges to displace the India-side proxies [Ref 02-§4] | Recurring monthly source-discovery task; if a new feed appears, adopt as primary. |
| A9 | Operator has continuous access to a laptop/browser for review-gate actions [Ref 03-§7] | If review-queue depth exceeds 10 items for > 48h, alert fires. |
| A10 | Nepal-India Trade Treaty duty-free status for cardamom/ginger/amriso remains in effect [Ref 01-§1.6, §2.6, §3.6] | DGFT notification monitor (FR-ING-10) surfaces any change. |
| A11 | Kalimati Market homepage continues to render prices server-side (i.e., no site rebuild to full-SPA) [Ref 02-§2.4] | Ingestion failure alert (FR-ALERT-3) after 3 consecutive Kalimati runs return empty tables. |
| A12 | LangGraph 0.6.x checkpointer API stability through Q3 2026 [Ref 03-§14, uncertainty notes] | CI build breaks on version upgrade; pinned in `pyproject.toml`. |

---

## 9. Constraints

### 9.1 Cost

Hard ceilings per NFR-COST-1 and NFR-COST-2. LLM cost is the elastic variable and is the single largest lever for budget management [Ref 03-§0, §6.4].

### 9.2 Solo-operator maintainability

Per NFR-MAINT-1. Every architectural decision must be justifiable in "can one person keep this running while holding a day job?" terms [Ref 03-§0]. This forbids: multi-service microservices, custom Kubernetes, hand-rolled observability, or any framework requiring specialist knowledge outside standard Python + AWS + SQL.

### 9.3 Legal / Terms of Service

Per NFR-RATE-* and Ref 02-§5:
- MUST respect `robots.txt` on Tier-3 news sites.
- MUST use a truthful User-Agent with contact email.
- MUST NOT scrape sites that block scraping in ToS: Twitter/X, Facebook, Agmarknet direct (`agmarknet.gov.in`), e-NAM.
- MUST attribute government open data (data.gov.in requires GODL-India attribution).
- MUST NOT redistribute full-text of copyrighted news articles — internal signal extraction only [Ref 02-§5].
- MUST register a private data.gov.in API key rather than using the public sample key in production [Ref 02-§2.3].

### 9.4 No trading automation

Per FR-HRG-6 and user spec §6. All actions surfaced by the system are advisory; the operator executes trades manually. No order-execution code paths, no broker API integrations, no auto-hedging.

### 9.5 Data residency

No cross-border data residency requirement identified — all data ingested is public, non-PII, and Nepal/India government-published or news-published. AWS us-east-1 is the target region for cost reasons [Ref 03-§0].

---

## 10. Success Metrics

| Metric | Target | Measurement |
|---|---|---|
| **Directional hit-rate — Cardamom Bold, 1w** | 60–68% (out-of-sample, rolling 90d) [Ref 04-§10.2] | Backtest harness monthly rerun; dashboard "Methodology" page |
| **Directional hit-rate — Cardamom Bold, 2w** | 58–66% [Ref 04-§10.2] | Same |
| **Directional hit-rate — Ginger Dried A, 1w** | 58–66% [Ref 04-§10.2] | Same |
| **Directional hit-rate — Ginger Dried A, 2w** | 56–64% [Ref 04-§10.2] | Same |
| **Directional hit-rate — Amriso seasonal outlook** | 60–72% [Ref 04-§10.2] | Backtest on annual harvest-to-Tihar mechanics |
| **Event-conditional shock precision** | 65–78% on the 12 backtest events (§2.6) [Ref 04-§10.2] | FR-BT-1 aggregate result |
| **Beat seasonal-naive baseline** | ≥ +5 pp on primary published horizons [Ref 04-§10.1] | McNemar p ≤ 0.10 vs baseline (FR-BT-4) |
| **Coverage — Cardamom** | ≥ 90% of trading days have a fresh forecast [Ref 04-§7] | Days with `forecasts` row + Tier-1 signal within 7d / total trading days |
| **Coverage — Ginger** | ≥ 90% of trading days have a fresh forecast [Ref 04-§7] | Same, 5d window |
| **Coverage — Amriso** | ≥ 10 seasonal-outlook forecasts per year | Row count |
| **Time-to-signal after triggering event** | < 24 h from `article_published_date` to draft forecast [NFR-PERF-1] | Timestamp diff on backtest |
| **Confidence calibration** | Brier score ≤ 0.22 on confidence ≥ 0.75 bucket [Ref 04-§5.3] | Rolling 90d |
| **Cost — MVP** | ≤ USD $200/month total [NFR-COST-1] | AWS + Anthropic invoices |
| **Uptime — MVP** | ≥ 95% availability of the ingestion pipeline [NFR-AVAIL-1] | CloudWatch synthetic |
| **Human review-queue latency** | p95 ≤ 24 h from queue entry to reviewer action | Timestamp diff |

---

## 11. Risks & Mitigations

The top 8 risks synthesised from all four research tracks:

| # | Risk | Likelihood | Impact | Mitigation |
|---|------|-----------|--------|------------|
| R1 | **Data source dies** (Spices Board changes URL; Kalimati rebuilds; DGFT retires notification page) [Ref 03-§13-Risk-2, Ref 02-§7] | High | High | Raw HTML in S3 for every fetch (FR-ING-12); weekly extraction-eval on 50 golden HTMLs; per-source ingestion-failure alert (FR-ALERT-3); documented fallbacks per source in §7. |
| R2 | **LLM cost blowout** from agent loops, retries, or forecast-rerun bugs [Ref 03-§13-Risk-1] | Medium | High | Hard token budget per run (NFR-COST-3); Langfuse per-trace cost alert (FR-ALERT-7); tiered model routing (Haiku for extraction, Sonnet only for reasoning); prompt caching enforced [Ref 03-§2.5]. |
| R3 | **Informal-trade blind-spot** — WhatsApp trader groups and unrecorded cross-border flow are structurally unreachable [Ref 02-§7, Ref 01-§5.3] | Certain | Medium | Explicit assumption A7 with detection mechanism; manual price-report form in dashboard for one exporter/co-op partner to submit weekly ground-truth [Ref 02-§4]; confidence weighting explicitly penalises single-source news cascades (FR-EXT-5, FR-REC-4). |
| R4 | **Regime change** — a rule that historically fired (e.g. India ginger ban → DOWN) stops applying after a policy shift [Ref 04-§9.5] | Medium | High | Rules carry `last_reviewed` and `applicable_until`; monthly backtest re-run auto-flags rules whose predictive value degrades; `regime_shift_suspected` flag with human-review workflow (FR-EC-*, FR-HRG-*). |
| R5 | **False confidence** — the system publishes a high-confidence forecast that turns out wrong, and the operator loses money [Ref 04-§0, §11 Decision 3] | Medium | High | Confidence formula geometric mean makes high-confidence hard to achieve without corroboration + freshness + backtest support (FR-FCST-7); adversarial second-pass (FR-FCST-12); mandatory human review at HIGH badge (FR-HRG-1); every forecast has evidence chain the operator can inspect. |
| R6 | **Legal / ToS violation** — scraping a site that prohibits it, or accidental Twitter/Facebook ingestion [Ref 02-§5] | Low | Medium | Hard-coded denylist (FR-ING-15); robots.txt enforcement (NFR-RATE-3); per-domain rate limits (NFR-RATE-1); truthful User-Agent (NFR-RATE-2); news full-text stored internally only, not redistributed. |
| R7 | **Solo-operator burnout** — the review queue grows, ingestion breakage accumulates, calendar goes unmaintained [Ref 03-§0, §14 uncertainty notes] | Medium | High | Alerting on review-queue depth (A9); documented ops runbook ≤ 5 pages (NFR-MAINT-1); default confidence thresholds tuned so ≤ 3 items/day hit HIGH badge under normal load; quarterly calendar review scheduled with reminders (Ref 04-§4.4). |
| R8 | **Over-fitting to historical shocks** — the rule set and prompt templates are optimised to backtest well on the 12 shock events but generalise poorly [Ref 04-§10.3] | Medium | High | Report McNemar's p-values vs seasonal-naive (FR-BT-4); prefer robustness-across-events over headline hit-rate; keep a held-out event set (E5, E7 as of MVP) that is NOT used during rule tuning; regression CI test (FR-BT-5). |

Secondary risks tracked but out of top-8: Nepali-language extraction quality drift (mitigated by weekly eval on hand-labelled test set [Ref 03-§13-Risk-4]); Amomum-vs-Elettaria species confusion (mitigated by FR-EXT-2 anti-confusion tests); single-AZ RDS failure (accepted at MVP per NFR-AVAIL-1); Playwright/chromium base-image bloat (build-time concern, mitigated in Dockerfile per Ref 03-§13).

---

## 12. Out of Scope (MVP)

Explicitly deferred to post-MVP or permanently:

- **Automated order execution / trading integration** — brokers, exchanges, physical settlement. Human-gated only (FR-HRG-6, user spec §6).
- **Mobile app** — browser-only Streamlit dashboard at MVP; alerts arrive via Telegram to phone [Ref 03-§7].
- **Multi-user auth & role-based access** — single operator model; role split (Analyst / Curator / Admin) into different humans is a future evolution [Ref 03-§7.4].
- **Additional commodities** — no turmeric, chilli, tea, coffee, cardamom-processing byproducts, etc. Only the three named commodities.
- **Non-Nepal-origin commodity forecasts** — the system forecasts Nepal-side prices only. India-side signals are ingested as exogenous features, not as forecast targets.
- **Daily-cadence point-price forecasts** — direction+magnitude-band only (FR-FCST-1, FR-FCST-2).
- **3-month directional forecasts** — 3-month view is narrative outlook only, not a directional call (FR-FCST-2).
- **Amriso 1-week / 2-week forecasts** — seasonal only (FR-FCST-3).
- **Cross-region AWS DR** — MVP is single-AZ, single-region (us-east-1).
- **Twitter/X, Facebook, WhatsApp ingestion** — not scrapeable within ToS (FR-ING-15, Ref 02-§Tier-7).
- **Bedrock AgentCore hosting** — LangGraph self-hosted at MVP; AgentCore Runtime revisit in Month 3+ [Ref 03-§1.2].
- **TimescaleDB or OpenSearch Serverless** — vanilla Postgres 16 + pgvector + pg_partman only [Ref 03-§4.2, §4.3].

---

## 13. Traceability Matrix (Appendix)

Legend: 01 = Market Analysis, 02 = Data Sources, 03 = Architecture, 04 = Forecasting Methodology.

| Requirement | 01 | 02 | 03 | 04 |
|---|:-:|:-:|:-:|:-:|
| §1 Executive Summary | ✔ | ✔ | ✔ | ✔ |
| §2 Business Context | ✔ | | | ✔ |
| §3 Personas | | | ✔ | |
| FR-ING-1 (Spices Board Cardamom) | ✔ | ✔ | | |
| FR-ING-2 (Cardamom backfill) | | ✔ | | |
| FR-ING-3 (Agmarknet Ginger) | | ✔ | | |
| FR-ING-4 (Kalimati Ginger) | | ✔ | | |
| FR-ING-5 (Kalimati Excel) | | ✔ | | |
| FR-ING-6 (NRB Forex) | | ✔ | | |
| FR-ING-7 (Kathmandu Post scraper) | ✔ | ✔ | | ✔ |
| FR-ING-8 (Nepal DoC) | ✔ | ✔ | | |
| FR-ING-9 (MoALD) | | ✔ | | |
| FR-ING-10 (DGFT notifications) | ✔ | ✔ | | ✔ |
| FR-ING-11 (Tier-3 news) | | ✔ | | |
| FR-ING-12 (Raw S3 snapshots) | | | ✔ | ✔ |
| FR-ING-13 (Rate-limit politeness) | | ✔ | ✔ | |
| FR-ING-14 (Amriso annual-only) | ✔ | ✔ | | ✔ |
| FR-ING-15 (Denylist) | | ✔ | | |
| FR-EXT-1 (Structured extraction) | | | ✔ | ✔ |
| FR-EXT-2 (Species disambiguation) | ✔ | | | ✔ |
| FR-EXT-3 (Event-type classification) | | | | ✔ |
| FR-EXT-4 (as_of vs published date) | | | | ✔ |
| FR-EXT-5 (Primary source cascade) | | | | ✔ |
| FR-EXT-6 (Grade taxonomy normalisation) | ✔ | | | ✔ |
| FR-EXT-7 (Haiku for extraction) | | | ✔ | |
| FR-REC-1 (Conflict detection) | | | | ✔ |
| FR-REC-2 (Sonnet reconciler) | | | ✔ | ✔ |
| FR-REC-3 (Anchor-grade human gate) | | | | ✔ |
| FR-REC-4 (Cascade cap) | | | | ✔ |
| FR-FS-* (Fact store) | | | ✔ | ✔ |
| FR-FCST-1 (JSON contract) | | | | ✔ |
| FR-FCST-2 (1w/2w only) | | | | ✔ |
| FR-FCST-3 (Amriso seasonal only) | ✔ | ✔ | | ✔ |
| FR-FCST-4 (Evidence array ≥3) | | | | ✔ |
| FR-FCST-5 (4-layer hybrid) | | | | ✔ |
| FR-FCST-6 (Defer to baseline) | | | | ✔ |
| FR-FCST-7 (Confidence formula) | | | | ✔ |
| FR-FCST-8 (Publishing thresholds) | | | | ✔ |
| FR-FCST-9 (Staleness gate) | | | | ✔ |
| FR-FCST-10 (Grade anchor-spread) | ✔ | | | ✔ |
| FR-FCST-11 (Anti-confusion prompt) | ✔ | | | ✔ |
| FR-FCST-12 (Adversarial pass) | | | | ✔ |
| FR-EC-* (Event calendar) | ✔ | | | ✔ |
| FR-HRG-* (Human review) | | | ✔ | ✔ |
| FR-BT-* (Backtest) | ✔ | | | ✔ |
| FR-DASH-* (Dashboard) | | | ✔ | ✔ |
| FR-ALERT-* (Alerts) | | | ✔ | ✔ |
| FR-ADMIN-* (Admin) | | | ✔ | |
| NFR-PERF-* | | | ✔ | ✔ |
| NFR-AVAIL-* | | | ✔ | |
| NFR-COST-* | | | ✔ | |
| NFR-RATE-* | | ✔ | ✔ | |
| NFR-SEC-* | | | ✔ | |
| NFR-OBS-* | | | ✔ | ✔ |
| NFR-MAINT-* | | | ✔ | |
| §6 Data Model | ✔ | | ✔ | ✔ |
| §7 External Dependencies | | ✔ | ✔ | |
| §8 Assumptions | ✔ | ✔ | ✔ | ✔ |
| §9 Constraints | | ✔ | ✔ | ✔ |
| §10 Success Metrics | | | ✔ | ✔ |
| §11 Risks | ✔ | ✔ | ✔ | ✔ |
| §12 Out of Scope | ✔ | ✔ | ✔ | ✔ |

---

## Contradiction Notes (across research tracks)

Explicit callouts where the four research tracks did not fully agree, or where the user spec was contradicted by research findings:

1. **Cardamom "SD" grade (user spec) vs FLCEN 3-tier (Track 1).** User spec lists Jumbo Jet / SD / Ordinary. Track 1 verifies Bold / Jumbo Jet / Ordinary. Requirements adopt Track 1's verified taxonomy. "SD" is preserved as an unknown-grade watchlist entry in case a regional variant surfaces during ingestion.

2. **Cardamom "AGEB / super-bold" (user spec) vs species distinction (Track 1).** User spec conflates Nepali *Amomum subulatum* with Kerala *Elettaria cardamomum* size grades. Requirements adopt Track 1's species-separation rule; FR-EXT-2 enforces this in code.

3. **Nepal share of global cardamom production: 52% vs 68% (Track 1 §5.2).** Two press citations disagree. Requirements do not commit to either; the dashboard displays "estimated 50–70%" with the two source citations.

4. **Broom Grass production 180,000 t/yr (Nepal Broom Association) vs 13,562 t/yr (Nepal DoC) (Track 1 §3.1).** Unresolved ~10× gap. Requirements store both with source attribution and surface both in the dashboard; do NOT reconcile silently.

5. **Cardamom Nepal-side price vs India-side Siliguri price (Track 1 §1.2 quirk vs Track 2 §4 workaround).** Track 1 notes Nepal-side quotes are typically HIGHER than India-side Singtam/Siliguri because Nepal quotes are for cured/graded product. Track 2 proposes using Siliguri as a PROXY for Nepal-side price. Requirements resolve: Siliguri is the daily anchor; a Nepal-side offset (learned from sparse Nepal quotes in Kathmandu Post articles) is applied per grade. This offset is a first-class feature in Layer B's prompt and revisited quarterly.

6. **AgentCore vs LangGraph (Track 3 §1).** Track 3 recommends LangGraph 0.6.11 at MVP with a documented migration path to AgentCore in Month 3+. Requirements commit to LangGraph at MVP; migration is out-of-scope for MVP.

7. **Bedrock vs Anthropic direct (Track 3 §2.2).** Same models, identical per-token pricing, but Anthropic direct has 2–4 week feature-parity lead. Requirements adopt Anthropic direct at MVP with Bedrock as documented fallback (NFR-AVAIL-3).

8. **INR-NPR treatment (Track 2 §2.2 vs Track 4 §2 S11).** Track 2 says INR-NPR is a peg and effectively a constant. Track 4 lists it as signal S11 with weight 0.20. Requirements resolve: fetched daily as scalar constant, weight 0.20 in the confidence formula for the specific case where FR-ALERT-5 (peg deviation) has fired; otherwise inactive.

---

*End of Requirements Document. Awaiting user approval before Application Design.*
