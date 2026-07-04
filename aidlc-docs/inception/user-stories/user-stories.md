# User Stories — Nepal Cash-Crop Price Forecasting Agent System (himalayan-arb)

**Version:** 1.0
**Date:** 2026-07-04
**Status:** Draft for approval
**Traces to:** `requirements.md` (60+ FRs across §4.1–4.11), `personas.md` (Rajesh, Priya, Admin, Fatima)

---

## How to read this document

- Stories are grouped by **Epic** (10 epics, per workflow specification).
- Each story has a unique ID `US-<epic>.<n>` and traces to at least one FR in `requirements.md`.
- Acceptance criteria use **GIVEN / WHEN / THEN** format and are machine-testable (no vague "looks good").
- **Priority** is one of: **MVP-Must** (day-1 required), **MVP-Should** (nice-to-have for MVP), **Post-MVP** (deferred).
- **MVP-Must count is bounded at ≤ 25 stories total** to keep MVP scope realistic for a solo operator on a $200/month budget.
- **Negative-case stories** are called out explicitly (source dies, LLM misbehaves, human overrides).

**Total stories:** 63
**MVP-Must:** 25
**MVP-Should:** 32
**Post-MVP:** 6

---

## EPIC 1: Fact Ingestion & Freshness

**Goal:** Bring in price / event / policy signals from the ~15 curated public sources on their proper cadences, with per-source politeness, raw-payload archival, and staleness detection.

### STORY US-1.1: Ingest daily Large Cardamom auction prices from Spices Board India

**As a** Rajesh (Trader)
**I want** the system to fetch Spices Board India daily large-cardamom auction prices for Singtam, Gangtok, and Siliguri (grades Badadana and Chotadana) every day
**So that** my 1w/2w cardamom forecast is always anchored to the freshest India-side auction data — the primary exogenous driver of Nepal cardamom price.

**Priority**: MVP-Must
**Traces to**: FR-ING-1, FR-ING-12, FR-ING-13

**Acceptance Criteria**:
- GIVEN a scheduled daily ingestion trigger fires WHEN the Spices Board scraper completes THEN a row exists in `price_facts` for each (date, market, grade) tuple published that day, keyed on `(date, market ∈ {Singtam,Gangtok,Siliguri}, grade ∈ {Badadana,Chotadana})`.
- GIVEN a successful fetch WHEN the raw HTML is retrieved THEN a byte-identical S3 object exists at a content-hashed key referenced by `price_facts.raw_snapshot_s3`.
- GIVEN 24 hours have elapsed after a published auction date WHEN the ingestion status is queried THEN `ingestion_runs.status = 'success'` for that source-run.
- GIVEN the Spices Board rate-limit policy of ≤ 1 request per 2 seconds WHEN a 24-hour ingestion window is inspected THEN the `rate_limit_violations` counter = 0.

### STORY US-1.2: Ingest daily Ginger mandi prices from Agmarknet API

**As a** Rajesh (Trader)
**I want** the system to fetch daily Ginger mandi prices from the data.gov.in Agmarknet API, at minimum covering Assam Hojai as a border-adjacent proxy
**So that** the Ginger forecast has India-side price context that leads the Nepal border price by 7–14 days.

**Priority**: MVP-Must
**Traces to**: FR-ING-3, FR-ING-12

**Acceptance Criteria**:
- GIVEN a valid data.gov.in API key WHEN the daily ingestion fires THEN ≥ 100 Ginger mandi rows/day are stored covering at minimum Assam Hojai.
- GIVEN a network failure on the Agmarknet API WHEN the run completes THEN `ingestion_runs.status ∈ {'partial','failed'}` and no partial `price_facts` rows are committed for the failed markets.
- GIVEN the run stores rows WHEN each row is inspected THEN `primary_source_id` references the `data.gov.in Agmarknet` entry in `sources_registry`.

### STORY US-1.3: Ingest daily Kalimati Ginger wholesale prices

**As a** Rajesh (Trader)
**I want** the system to scrape the Kalimati Market homepage daily and store the Ginger min/max/avg wholesale price in NPR/kg
**So that** I have the only public Nepal-side wholesale Ginger anchor to compare against India-side.

**Priority**: MVP-Must
**Traces to**: FR-ING-4, FR-ING-13

**Acceptance Criteria**:
- GIVEN the Kalimati homepage renders server-side WHEN the daily scraper runs THEN one Ginger row is stored with `price_value`, `price_unit='kg'`, `price_currency='NPR'`, and `market='Kalimati'`.
- GIVEN Kalimati has been unreachable for 5 consecutive days WHEN the freshness check runs THEN a staleness flag surfaces on the dashboard for Ginger and Assumption A11 is marked "under review".
- GIVEN the scraper respects rate limits WHEN inspected THEN ≤ 1 request per 5 seconds is enforced.

### STORY US-1.4: Detect Tier-1 signal staleness per commodity

**As a** Rajesh (Trader)
**I want** the dashboard to show a red staleness banner per commodity when its Tier-1 signal has exceeded the per-commodity threshold (Cardamom 7d, Ginger 5d, Amriso 30d)
**So that** I do not act on a forecast built from decayed inputs.

**Priority**: MVP-Must
**Traces to**: FR-FCST-9, FR-DASH-5, FR-ALERT-2

**Acceptance Criteria**:
- GIVEN the most-recent Tier-1 fact for Cardamom is > 7 days old WHEN the dashboard loads THEN a red "STALE" banner is visible on the Cardamom forecast card and the current forecast emits `direction=FLAT` with `suppressed_reason='tier1_stale'`.
- GIVEN a fresh Cardamom Tier-1 fact is ingested WHEN the dashboard refreshes THEN the staleness banner clears within 1 hour.
- GIVEN staleness persists WHEN 24 hours have passed since last alert THEN a `severity=warn` Telegram alert fires for that commodity, and no more than one such alert per day.

### STORY US-1.5: Ingest DGFT policy notifications daily

**As a** Rajesh (Trader)
**I want** the system to check DGFT notifications daily for any circular mentioning HS 0908 / 0910 / 1401
**So that** I get a 24-hour lead on India policy actions historically linked to 60–90% price crashes.

**Priority**: MVP-Should
**Traces to**: FR-ING-10, FR-EC-3, FR-ALERT-6

**Acceptance Criteria**:
- GIVEN a DGFT notification page is fetched WHEN a document mentions HS 0908, 0910, or 1401 THEN an event-calendar draft row is created with `status='draft'`, `recurrence='one_off'`, and the notification URL.
- GIVEN a draft event is created from DGFT WHEN it is committed THEN a `severity=warn` Telegram alert fires containing the notification URL.
- GIVEN no matching notifications exist WHEN the daily run completes THEN `ingestion_runs.status='success'` and no draft events are created.

### STORY US-1.6: One-time historical backfill of Spices Board cardamom archive

**As a** Priya (Analyst)
**I want** a one-time backfill of the Spices Board large-cardamom archive (~4,142 rows across 415 pages)
**So that** the backtest harness has ≥ 5 years of India-side auction data for historical shock replay.

**Priority**: MVP-Should
**Traces to**: FR-ING-2, FR-BT-2

**Acceptance Criteria**:
- GIVEN the backfill script runs WHEN it completes THEN `SELECT COUNT(*) FROM price_facts WHERE primary_source_id = spices_board_large` ≥ 4,000.
- GIVEN backfill throttling WHEN inspected THEN rate-limit violations = 0 over the entire run.

### STORY US-1.7: Ingest Tier-3 Nepal news for keyword-matched articles

**As a** Priya (Analyst)
**I want** Kathmandu Post, HimalPress, and Nepali Times business articles matching the commodity/policy keyword set to be ingested daily
**So that** the fact store has narrative context (trader quotes, event framing) beyond pure price feeds.

**Priority**: MVP-Should
**Traces to**: FR-ING-7, FR-ING-11, FR-ING-13, NFR-RATE-3

**Acceptance Criteria**:
- GIVEN a scheduled daily run WHEN articles matching {"cardamom","alaichi","ginger","aduwa","broom","amriso","kucho","Kakarvitta","Panitanki","Nepalgunj","DGFT","quarantine","FLCEN"} are found THEN each is stored in `articles` with URL + full text + matched keywords tagged.
- GIVEN a Tier-3 domain's `robots.txt` WHEN the scraper starts THEN the scraper respects the domain's crawl rules (verified per NFR-RATE-3).
- GIVEN Tier-3 rate limit (≤ 1 req/hour) WHEN inspected THEN violations = 0.

### STORY US-1.8: Enforce hard-coded scraping denylist

**As an** Admin
**I want** the fetch layer to hard-fail on any attempt to scrape Twitter/X, Facebook, WhatsApp, Agmarknet direct site (agmarknet.gov.in), or e-NAM
**So that** the system cannot accidentally violate Terms of Service.

**Priority**: MVP-Should
**Traces to**: FR-ING-15, §9.3 (ToS constraints)

**Acceptance Criteria**:
- GIVEN a fetch is attempted against `agmarknet.gov.in`, `twitter.com`, `x.com`, `facebook.com`, or `enam.gov.in` WHEN the fetch layer processes the request THEN the request is refused before any network call is made and an error is logged.
- GIVEN the denylist WHEN configuration is inspected THEN it is enforced in code, not database.

---

## EPIC 2: Fact Extraction with Disambiguation

**Goal:** Turn raw HTML/PDF/JSON into structured, validated, species-disambiguated `price_fact` and event rows.

### STORY US-2.1: Extract structured price facts via LLM tool-call

**As a** Rajesh (Trader)
**I want** every ingested source's price information to be turned into structured `price_fact` rows with commodity, species, grade, market, price, currency, unit, and dates
**So that** downstream forecasting can reason on structured data instead of raw text.

**Priority**: MVP-Must
**Traces to**: FR-EXT-1, FR-EXT-7

**Acceptance Criteria**:
- GIVEN an ingested article or price feed WHEN the extraction node runs THEN produced `price_fact` rows pass the JSON schema validator on all mandatory fields.
- GIVEN an extraction call WHEN `llm_calls` is inspected THEN `phase='extract'` and `model` starts with `claude-haiku` for cost control.
- GIVEN an article contains no price data WHEN extraction runs THEN 0 `price_fact` rows are produced and no error is raised.

### STORY US-2.2: Disambiguate Amomum subulatum from Elettaria cardamomum

**As a** Rajesh (Trader)
**I want** facts about Kerala small green cardamom (*Elettaria cardamomum*, AGEB grades, Kochi/MCX) to be tagged `species=elettaria_cardamomum` and excluded from Nepal large-cardamom forecast evidence
**So that** my forecast is never contaminated by cross-species price data.

**Priority**: MVP-Must
**Traces to**: FR-EXT-2, FR-FCST-11

**Acceptance Criteria**:
- GIVEN a source article mentioning Kochi, Kerala, AGEB, "small green", or MCX cardamom futures WHEN extraction runs THEN produced facts carry `species='elettaria_cardamomum'`.
- GIVEN a Nepal cardamom forecast is generated WHEN evidence candidates are queried THEN 0 facts with `species='elettaria_cardamomum'` appear in the evidence array.
- GIVEN the anti-confusion unit test suite WHEN executed THEN a known small-cardamom article does not surface as evidence in any Nepal cardamom forecast.

### STORY US-2.3: Flag unknown grades for human review

**As a** Priya (Analyst)
**I want** any grade string from a source that does not resolve to a `grade_taxonomy.grade_code` to raise an `unknown_grade_encountered` review flag
**So that** silent ingestion of a mystery grade does not pollute the fact store.

**Priority**: MVP-Should
**Traces to**: FR-EXT-6, §6.3 (Grade Taxonomy)

**Acceptance Criteria**:
- GIVEN an extraction produces a `grade` string not in `grade_taxonomy` WHEN the row is committed THEN a review flag `unknown_grade_encountered` is set and the fact appears in the Admin dashboard flagged list.
- GIVEN an unknown grade WHEN the Admin resolves it (add-to-taxonomy or reject) THEN the flag is cleared and the fact is either promoted to a valid grade or marked `resolution_status='rejected'`.

### STORY US-2.4: Separate as_of_date from article_published_date

**As a** Priya (Analyst)
**I want** each `price_fact` to carry both `as_of_date` (effective price date) and `article_published_date`, and to be flagged `stale_price_suspected=true` when the gap > 30 days
**So that** old prices reported in new articles are not treated as fresh evidence.

**Priority**: MVP-Should
**Traces to**: FR-EXT-4, FR-FCST-9

**Acceptance Criteria**:
- GIVEN a source that specifies an effective date WHEN extraction runs THEN `as_of_date` is populated distinct from `article_published_date`.
- GIVEN a source that does NOT specify an effective date WHEN extraction runs THEN `as_of_date IS NULL` and `extraction_confidence ≤ 0.3`.
- GIVEN `article_published_date - as_of_date > 30 days` WHEN the row is committed THEN `stale_price_suspected=true`.

### STORY US-2.5 [NEGATIVE CASE]: Reject LLM output that fails JSON schema validation

**As a** Priya (Analyst)
**I want** an LLM extraction response that does not match the tool-call JSON schema to be rejected and logged, not silently coerced
**So that** malformed or hallucinated extraction cannot corrupt the fact store.

**Priority**: MVP-Should
**Traces to**: FR-EXT-1

**Acceptance Criteria**:
- GIVEN an LLM response missing a required field (e.g., `price_value`) WHEN the schema validator runs THEN the response is rejected, no `price_fact` row is written, and the failure is logged with `trace_id`.
- GIVEN N schema-invalid responses in a single ingestion run WHEN the run completes THEN `ingestion_runs.status='partial'` with `error_message` capturing the failure count.
- GIVEN 3 consecutive extraction failures on the same source WHEN observed THEN a `severity=warn` alert is queued (dedup respected).

### STORY US-2.6: Detect single-source cascade in corroboration

**As a** Priya (Analyst)
**I want** N articles same-day quoting the same primary source to count as corroboration = 1, not N
**So that** a single FLCEN quote re-reported across five outlets does not falsely inflate forecast confidence.

**Priority**: MVP-Should
**Traces to**: FR-EXT-5, FR-REC-4, FR-FCST-7

**Acceptance Criteria**:
- GIVEN 5 articles ingested same day all citing the same trader quote WHEN the reconciliation node computes corroboration THEN the corroboration count = 1.
- GIVEN the cascade detection unit test WHEN executed THEN the assertion `corroboration_count == 1` passes on the fixture set.

### STORY US-2.7: Classify each fact by event type

**As a** Priya (Analyst)
**I want** every extracted fact classified into exactly one primary event_type from the enumerated set
**So that** downstream rules can filter facts by type (harvest, festival, policy, border, etc.).

**Priority**: MVP-Should
**Traces to**: FR-EXT-3

**Acceptance Criteria**:
- GIVEN a fact is extracted WHEN classification runs THEN `event_type ∈ {harvest, festival, policy, border, monsoon, weather_anom, disease, price_quote, trade_body_statement, production_report}` and exactly one value is set.
- GIVEN an article that describes both a border action AND a price quote WHEN extraction runs THEN one fact per event_type is produced.

---

## EPIC 3: Reconciliation & Conflict Surfaces

**Goal:** Detect contradictions across sources and route them for AI-proposed and (when high-impact) human resolution.

### STORY US-3.1: Detect price conflicts across sources

**As a** Priya (Analyst)
**I want** the system to open a `conflicts` row whenever ≥ 2 facts for the same (commodity, grade, market, as_of_date) disagree by > 15%
**So that** I know which prices in the fact store are contested before I trust a forecast that uses them.

**Priority**: MVP-Must
**Traces to**: FR-REC-1

**Acceptance Criteria**:
- GIVEN two facts for the same (commodity=large_cardamom, grade=Bold, market=Birtamod, as_of_date=D) with prices Rs 2,000 and Rs 2,400 (20% divergence) WHEN reconciliation runs THEN one `conflicts` row is created with both `disputing_fact_ids`, `divergence_pct=20`, and `resolution_status='open'`.
- GIVEN two facts differ by 10% (below threshold) WHEN reconciliation runs THEN no conflict row is created.
- GIVEN the conflict unit-test fixture WHEN executed THEN the created conflict is retrievable via `SELECT * FROM conflicts WHERE resolution_status='open'`.

### STORY US-3.2: AI proposes conflict resolution with rationale

**As a** Priya (Analyst)
**I want** the reconciliation LLM (Sonnet 4.6) to propose a resolution for every open conflict within 1 hour, with a rationale citing which facts drove the decision
**So that** I can approve/reject with a defensible starting point rather than starting from scratch.

**Priority**: MVP-Must
**Traces to**: FR-REC-2

**Acceptance Criteria**:
- GIVEN a `conflicts` row exists with `resolution_status='open'` WHEN 1 hour has passed since `created_at` THEN `ai_proposed_resolution` is populated with `{action ∈ {accept_a, accept_b, accept_both_wider_bounds, reject_both}, chosen_fact_id, rationale}`.
- GIVEN a rationale is populated WHEN inspected THEN it references specific `price_fact_ids` — no generic wording without evidence anchors.
- GIVEN the AI proposal is written WHEN `resolution_status` is inspected THEN it transitions `open → ai_proposed`.

### STORY US-3.3: Human review gate for anchor-grade conflicts

**As a** Priya (Analyst)
**I want** any anchor-grade conflict (Cardamom Bold, Ginger Dried A) within 7 days of a scheduled forecast run to require human approval before being committed
**So that** the AI cannot auto-resolve a conflict that could flip my primary forecast's direction.

**Priority**: MVP-Should
**Traces to**: FR-REC-3, FR-HRG-4

**Acceptance Criteria**:
- GIVEN a `conflicts` row on (commodity=large_cardamom, grade='CARD_BOLD', as_of_date within 7d of next scheduled forecast run) WHEN the AI proposal is complete THEN `resolution_status='pending_human'`, not `committed`.
- GIVEN `resolution_status='pending_human'` WHEN a forecast run executes THEN the conflict-flagged facts are excluded from the evidence array until human commits.
- GIVEN the human clicks Approve WHEN the action is recorded THEN `resolution_status='committed'` and `resolved_by`+`resolved_at` are populated.

### STORY US-3.4: Non-anchor conflicts auto-commit AI proposal

**As a** Priya (Analyst)
**I want** conflicts on non-anchor grades or outside the 7-day forecast window to auto-commit the AI's proposal without human review
**So that** the review queue stays manageable (≤ 3 items/day per NFR-MAINT-1).

**Priority**: MVP-Should
**Traces to**: FR-REC-2, FR-REC-3

**Acceptance Criteria**:
- GIVEN a conflict on a non-anchor grade (e.g., Cardamom Ordinary) with AI proposal populated WHEN 1 hour has passed THEN `resolution_status='committed'` automatically.
- GIVEN an auto-committed resolution WHEN the operator queries recent auto-commits THEN they are visible in the Admin audit log.

---

## EPIC 4: Directional Forecast with Evidence Chain

**Goal:** Produce 1w/2w directional forecasts per commodity × grade with a mandatory dated-evidence array, four-layer hybrid, and human review at HIGH badge.

### STORY US-4.1: Publish 1w and 2w directional forecasts per commodity × grade

**As a** Rajesh (Trader)
**I want** the system to publish a 1w and 2w directional forecast (UP/FLAT/DOWN + magnitude band + confidence) for each of Cardamom Bold, Cardamom Jumbo Jet, Cardamom Ordinary, and Ginger Dried A
**So that** I have a horizon-appropriate directional call for every commodity × grade I trade.

**Priority**: MVP-Must
**Traces to**: FR-FCST-1, FR-FCST-2, FR-FCST-10

**Acceptance Criteria**:
- GIVEN a scheduled forecast run completes WHEN `forecasts` is queried THEN one row exists per (commodity=large_cardamom, grade ∈ {CARD_BOLD,CARD_JUMBO,CARD_ORDINARY}, horizon ∈ {1w,2w}) and per (commodity=ginger, grade=GIN_DRIED_A, horizon ∈ {1w,2w}).
- GIVEN each forecast WHEN validated THEN `direction ∈ {UP,FLAT,DOWN}`, `magnitude_band ∈ {SLIGHT,MODERATE,SHARP,CRISIS}`, and `confidence ∈ [0,1]`.
- GIVEN a UI query for the 3-month horizon WHEN executed THEN no directional forecast rows exist (only optional `seasonal_outlook` narrative allowed).

### STORY US-4.2: Every forecast carries ≥ 3 dated evidence fact IDs

**As a** Rajesh (Trader)
**I want** every published forecast to reference at least 3 fact-store IDs with `observed_at ≤ generated_at`, and any forecast with < 3 evidence facts to be auto-rejected
**So that** "black-box" outputs are physically impossible.

**Priority**: MVP-Must
**Traces to**: FR-FCST-4, FR-FS-5

**Acceptance Criteria**:
- GIVEN a forecast is generated with 2 evidence fact IDs WHEN the write endpoint is called THEN the write is rejected with error `insufficient_evidence`.
- GIVEN a published forecast WHEN its `evidence_fact_ids` array is queried THEN every referenced `price_fact_id` resolves to a real fact with `observed_at ≤ forecast.generated_at`.
- GIVEN a stable fact ID from a 12-month-old forecast WHEN queried today THEN the fact is retrievable identically (FR-FS-5).

### STORY US-4.3: Defer to seasonal-naive baseline when hybrid model does not beat it

**As a** Priya (Analyst)
**I want** the forecast to emit `direction=FLAT` with `suppressed_reason='system_defers_to_baseline'` when Layers A+B cannot beat Layer C on the trailing 90-day rolling backtest
**So that** the system never overclaims edge it does not have.

**Priority**: MVP-Must
**Traces to**: FR-FCST-6

**Acceptance Criteria**:
- GIVEN the trailing 90-day backtest for (commodity, grade, horizon) shows Layer A+B hit-rate ≤ Layer C hit-rate WHEN the next forecast runs THEN `direction=FLAT`, `suppressed_reason='system_defers_to_baseline'`, and the UI displays the deferral state prominently.
- GIVEN Layer A+B > Layer C WHEN forecast runs THEN the directional call is published normally.

### STORY US-4.4: HIGH-confidence forecasts require human approval before publishing

**As a** Priya (Analyst)
**I want** any forecast with confidence ≥ 0.75 to enter `pending_review` status and require my approval before it is marked `published` or triggers any alerts
**So that** a mis-calibrated HIGH forecast cannot fire a Telegram alert to Rajesh's phone unchecked.

**Priority**: MVP-Must
**Traces to**: FR-HRG-1, FR-HRG-5

**Acceptance Criteria**:
- GIVEN a forecast with `confidence ≥ 0.75` is generated WHEN written THEN `review_status='pending_review'` and the row does NOT appear on the trader-view forecast card.
- GIVEN a pending forecast WHEN Priya clicks Approve THEN `review_status='human_approved' → 'auto_published'`, `reviewed_by` and `reviewed_at` are set, and the HIGH-badge Telegram alert fires.
- GIVEN a pending forecast WHEN Priya clicks Reject THEN `review_status='rejected'`, the trader-view remains empty for that horizon, and no alert fires.

### STORY US-4.5: Compute confidence as weighted geometric mean of 5 subscores

**As a** Priya (Analyst)
**I want** confidence computed as the weighted geometric mean of freshness (0.30), corroboration (0.25), conflict-penalty (0.15), analogue-backtest (0.15), and layer-agreement (0.15) subscores
**So that** confidence is hard to inflate — a low score on any factor drags the whole confidence down.

**Priority**: MVP-Should
**Traces to**: FR-FCST-7, FR-FCST-8

**Acceptance Criteria**:
- GIVEN synthetic subscore inputs {0.9, 0.9, 0.9, 0.9, 0.1} WHEN the confidence formula runs THEN the output is materially penalised by the 0.1 factor (< 0.5, per geometric mean property).
- GIVEN confidence = 0.78 WHEN a badge is assigned THEN `badge='HIGH'`; GIVEN confidence = 0.65 THEN `badge='MEDIUM'`; GIVEN confidence = 0.42 THEN `badge='LOW'`; GIVEN confidence < 0.40 THEN `direction=FLAT` and no directional call published.
- GIVEN the confidence-formula unit test suite WHEN executed THEN all threshold-boundary cases pass.

### STORY US-4.6: Adversarial second-pass on confidence ≥ 0.6

**As a** Priya (Analyst)
**I want** every forecast with confidence ≥ 0.6 to be re-run through the LLM to argue the OPPOSITE direction using the same facts, and to downgrade confidence by 0.15 if the counter-argument is materially compelling
**So that** the system self-critiques before publishing.

**Priority**: MVP-Should
**Traces to**: FR-FCST-12

**Acceptance Criteria**:
- GIVEN a forecast with confidence 0.72 WHEN the adversarial pass runs THEN a second LLM output arguing the opposite direction is stored in `adversarial_pass`.
- GIVEN the counter-argument is judged "materially compelling" by the reconciler WHEN the final confidence is computed THEN it is downgraded by 0.15.
- GIVEN a HIGH-confidence forecast downgraded below 0.75 by adversarial pass WHEN inspected THEN it no longer enters the HIGH-badge review queue.

### STORY US-4.7 [NEGATIVE CASE]: Rajesh overrides / rejects a HIGH-confidence forecast

**As a** Rajesh (Trader in Analyst mode / Priya)
**I want** to reject a pending HIGH-confidence forecast with a note capturing why (out-of-system information, gut disagreement, source suspicion)
**So that** I can prevent publication of a forecast I don't trust, and the reason is auditable later.

**Priority**: MVP-Must
**Traces to**: FR-HRG-5, FR-ADMIN-3

**Acceptance Criteria**:
- GIVEN a pending forecast WHEN Priya selects Reject and enters a rejection note THEN `review_status='rejected'`, `reviewed_by`, `reviewed_at`, and the note are persisted to the review audit log.
- GIVEN a rejected forecast WHEN the trader dashboard loads THEN the tile for that (commodity, grade, horizon) shows the previous approved forecast (or FLAT if none) and NOT the rejected one.
- GIVEN Priya queries the audit log 60 days later by `target_type='forecast'` and `action='reject'` THEN the record with the original note is retrievable.

### STORY US-4.8: Amriso publishes seasonal outlooks only (no 1w/2w)

**As a** Rajesh (Trader)
**I want** Amriso (broom grass) to publish ONLY a monthly seasonal outlook, never a 1w or 2w directional forecast
**So that** the system does not fake edge on a commodity with no daily/weekly price data.

**Priority**: MVP-Should
**Traces to**: FR-FCST-3, FR-ING-14

**Acceptance Criteria**:
- GIVEN a forecast run over Amriso WHEN `forecasts` is queried THEN 0 rows with `commodity=broom_grass AND horizon IN ('1w','2w')` exist.
- GIVEN a scheduled monthly run WHEN it completes THEN one row per Amriso grade exists with `horizon='seasonal_outlook'`.

---

## EPIC 5: Event Calendar Management

**Goal:** First-class, versioned, human-curatable calendar of recurring and ad-hoc events that gate forecasts.

### STORY US-5.1: Event calendar is a first-class Postgres table

**As a** Priya (Analyst)
**I want** the event calendar stored as a Postgres table with versioning (not a config file)
**So that** edits are audited and point-in-time replay for backtests works.

**Priority**: MVP-Must
**Traces to**: FR-EC-1, FR-EC-4, FR-BT-2

**Acceptance Criteria**:
- GIVEN the schema is inspected WHEN reviewed THEN the `event_calendar` table exists with all fields per requirements §6.3.
- GIVEN a row is edited WHEN committed THEN a new row is inserted with `supersedes=<old_id>` and the old row is retained (not overwritten).
- GIVEN a backtest replays event E3 (2017-07-08) WHEN it queries the event calendar THEN only rows with `effective_at ≤ 2017-07-08` are visible.

### STORY US-5.2: Event calendar pre-populated with ≥ 10 recurring events

**As a** Priya (Analyst)
**I want** the calendar seeded at MVP with cardamom harvest (Sep–Nov), ginger harvest (Nov–Feb + Mar–May), broom-grass harvest (Oct–Dec), Dashain/Tihar, Diwali, Indian wedding seasons, Ramadan T-30, Hajj, Christmas export, Indian monsoon onset
**So that** the Ramadan / harvest / festival rules can fire on day 1 without me hand-populating the calendar.

**Priority**: MVP-Must
**Traces to**: FR-EC-2

**Acceptance Criteria**:
- GIVEN a fresh MVP install WHEN the calendar is queried THEN ≥ 10 rows exist with `status='active'` and `recurrence != 'one_off'`.
- GIVEN the calendar seed WHEN inspected THEN it includes at minimum: cardamom_harvest, ginger_harvest_main, broom_grass_harvest, dashain_tihar, diwali, ramadan_lead_t30, hajj, christmas_export, indian_monsoon_onset.

### STORY US-5.3: Human-approve ad-hoc events drafted from DGFT/news

**As a** Priya (Analyst)
**I want** ad-hoc events drafted by the ingestion agent (from DGFT PDFs, keyword-matched news) to require my approval before they influence any forecast
**So that** hallucinated or spurious events do not distort the model.

**Priority**: MVP-Should
**Traces to**: FR-EC-3, FR-HRG-3

**Acceptance Criteria**:
- GIVEN the ingestion agent parses a DGFT notification WHEN it creates an event row THEN `status='draft'` and `recurrence='one_off'`.
- GIVEN `status='draft'` WHEN a forecast run executes THEN Layer A rules do NOT fire on that draft event.
- GIVEN Priya approves the draft WHEN the action commits THEN `status='active'` and the event participates in subsequent forecast runs.

### STORY US-5.4: Ramadan T-30 rule fires on lunar-adjusted date annually

**As a** Rajesh (Trader)
**I want** the Ramadan T-30 rule (R-CAR-RAMADAN) to fire on the lunar-calendar-adjusted date each year (~11-day backward Gregorian shift)
**So that** cardamom pre-Ramadan surges are anticipated regardless of Gregorian drift.

**Priority**: MVP-Should
**Traces to**: FR-EC-6

**Acceptance Criteria**:
- GIVEN the Islamic calendar library returns Ramadan 2027 start = 2027-02-18 WHEN the T-30 trigger date is computed THEN it fires on 2027-01-19.
- GIVEN the annual re-seed of Ramadan events WHEN executed THEN the next 5 Ramadan T-30 dates are pre-populated with correct lunar dates.

---

## EPIC 6: Backtest Harness

**Goal:** Replay the 12 dated historical shocks with strict point-in-time discipline; measure hit-rate, lead-time, Brier, McNemar vs seasonal-naive.

### STORY US-6.1: Replay all 12 historical shock events

**As a** Priya (Analyst)
**I want** the backtest harness to replay all 12 shocks (E1–E12 per §2.6) and produce a per-event report of predicted-vs-actual direction, magnitude, confidence, lead-time, and full evidence chain
**So that** the system's claimed 58–68% hit rate is provable.

**Priority**: MVP-Must
**Traces to**: FR-BT-1, FR-BT-4, FR-BT-6

**Acceptance Criteria**:
- GIVEN the backtest is invoked WHEN it completes THEN `backtest_runs` contains 12 rows, one per event E1–E12.
- GIVEN each row WHEN inspected THEN it has populated fields `directional_hit`, `lead_time_days`, `magnitude_in_band`, `brier_score`, `mcnemar_p_value`.
- GIVEN each event WHEN drilled into THEN the full evidence chain (facts, active events, rules fired, LLM prompt+output) is retrievable via `report_s3`.

### STORY US-6.2: Enforce strict point-in-time (no look-ahead leakage)

**As a** Priya (Analyst)
**I want** every backtest run to exclude facts with `observed_at ≥ event_date` OR `ingested_at ≥ event_date`
**So that** future data cannot leak into a historical forecast and inflate the backtest score.

**Priority**: MVP-Must
**Traces to**: FR-BT-2, FR-FS-4

**Acceptance Criteria**:
- GIVEN a backtest run for event E1 (2016-01-09) WHEN it queries the fact store THEN 0 facts with `observed_at ≥ 2016-01-09` OR `ingested_at ≥ 2016-01-09` appear in the evidence array.
- GIVEN the leakage-diff test WHEN run with and without the time-gate THEN the two outputs are materially different; if identical, the test fails.

### STORY US-6.3: CI regression gate on backtest hit-rate

**As a** Priya (Analyst)
**I want** CI to fail if aggregate backtest directional hit-rate drops > 5 percentage points vs the last committed baseline
**So that** a rule or prompt change that regresses the system is caught before merge.

**Priority**: MVP-Should
**Traces to**: FR-BT-5

**Acceptance Criteria**:
- GIVEN the CI workflow WHEN a PR reduces aggregate hit-rate from 63% to 57% (Δ 6pp) THEN the build fails with a clear diagnostic.
- GIVEN the CI workflow WHEN a PR keeps hit-rate within 5pp of baseline THEN the build passes.

---

## EPIC 7: Dashboard Views

**Goal:** Browser-accessible Streamlit dashboard exposing all trader / analyst / admin surfaces, all evidence-first.

### STORY US-7.1: Forecast Timeline as the primary trader view

**As a** Rajesh (Trader)
**I want** the Forecast Timeline view to show current + historical forecasts per commodity × grade, with direction badge, magnitude, confidence, HIGH/MEDIUM/LOW/DEFERRED tag, and expandable evidence chain
**So that** I go from opening the dashboard to a trust-worthy directional call in ≤ 30 seconds.

**Priority**: MVP-Must
**Traces to**: FR-DASH-2

**Acceptance Criteria**:
- GIVEN the dashboard loads WHEN the Forecast Timeline is rendered THEN each (commodity, grade) tile shows current 1w and 2w forecast with direction badge, magnitude, confidence 0–1, and HIGH/MEDIUM/LOW/DEFERRED badge.
- GIVEN Rajesh clicks the evidence-chain expander WHEN it opens THEN ≥ 3 dated fact IDs are visible, each with source name, date, and a link that resolves to the raw S3 snapshot in one click.
- GIVEN the p95 page-load benchmark WHEN measured on warm cache THEN load time ≤ 3 seconds (NFR-PERF-2).

### STORY US-7.2: Source Drill-Down for fact-store search

**As a** Priya (Analyst)
**I want** a filterable `price_facts` table by (commodity, grade, market, date range, tier, source_id) with a raw-S3 link per row
**So that** I can validate any fact end-to-end without leaving the dashboard.

**Priority**: MVP-Should
**Traces to**: FR-DASH-3, FR-FS-1

**Acceptance Criteria**:
- GIVEN the Source Drill-Down loads WHEN filters are applied THEN the table shows only matching rows in ≤ 3 seconds.
- GIVEN a row WHEN the S3 link is clicked THEN the raw HTML/PDF/JSON of the source snapshot is returned successfully (no 404).

### STORY US-7.3: Review Queue view

**As a** Priya (Analyst)
**I want** a Review Queue showing forecasts + conflicts + events pending human review, with single-action Approve / Reject / Edit-and-Approve
**So that** I can clear the queue in one sitting.

**Priority**: MVP-Should
**Traces to**: FR-DASH-9, FR-HRG-5

**Acceptance Criteria**:
- GIVEN pending items exist WHEN the Review Queue loads THEN all `review_status='pending_review'` forecasts, `resolution_status='pending_human'` conflicts, and `status='draft'` events are listed with time-in-queue.
- GIVEN a queue item WHEN Priya clicks Approve/Reject/Edit THEN the action completes in one round-trip, the item disappears from the queue, and the audit-log entry is written.

### STORY US-7.4: Staleness Panel

**As a** Rajesh (Trader)
**I want** a Staleness Panel showing, per commodity, days since last Tier-1 signal with red highlight if past threshold
**So that** I know at a glance which forecasts are living on stale data.

**Priority**: MVP-Must
**Traces to**: FR-DASH-5, FR-FCST-9

**Acceptance Criteria**:
- GIVEN staleness thresholds (Cardamom 7d, Ginger 5d, Amriso 30d) WHEN a commodity's Tier-1 signal is > threshold THEN the panel row is coloured red.
- GIVEN a fresh Tier-1 ingestion completes WHEN the panel refreshes THEN the days-since counter resets and the colour normalises within 1 hour.

### STORY US-7.5: Conflicts Panel

**As a** Priya (Analyst)
**I want** a Conflicts Panel listing open / AI-proposed / pending-human conflict rows with side-by-side disputing facts and a Resolve action
**So that** I resolve conflicts end-to-end in the dashboard without opening five browser tabs.

**Priority**: MVP-Should
**Traces to**: FR-DASH-4

**Acceptance Criteria**:
- GIVEN open conflicts exist WHEN the Conflicts Panel loads THEN each row shows both disputing facts side-by-side with source name, price, date, and raw-S3 link.
- GIVEN Priya clicks Resolve WHEN she selects an action (accept A / accept B / accept both / reject both) THEN `resolution_status` transitions accordingly and the row disappears from the "open" filter.

### STORY US-7.6: Grade View with anchor-and-spread visualisation

**As a** Rajesh (Trader)
**I want** a Grade View pivoting price by grade × market × date for each commodity, with anchor-and-spread ratios visualised (Jumbo Jet 0.93×Bold ± 3%, Ordinary 0.87×Bold ± 4%)
**So that** I can see when a derived grade is temporarily mispriced against the anchor.

**Priority**: MVP-Should
**Traces to**: FR-DASH-6, FR-FCST-10

**Acceptance Criteria**:
- GIVEN Cardamom price data across Bold, Jumbo Jet, Ordinary WHEN the Grade View renders THEN the spread ratios are computed and displayed with the ±band overlaid.
- GIVEN a market where Jumbo Jet = 0.85×Bold (outside 0.93 ± 0.03 band) WHEN the view renders THEN the outlier is flagged visually.

### STORY US-7.7: Event Calendar Editor

**As a** Priya (Analyst)
**I want** an Event Calendar Editor supporting list, diff, approve/reject workflow for recurring and ad-hoc events
**So that** curation is an in-dashboard action, not a database task.

**Priority**: MVP-Should
**Traces to**: FR-DASH-8, FR-EC-3, FR-EC-4

**Acceptance Criteria**:
- GIVEN the editor loads WHEN Priya adds a new recurring event THEN a row is inserted with `status='active'` and the new event participates in the next forecast run.
- GIVEN Priya edits an existing event WHEN she saves THEN a new row is inserted with `supersedes=<old_id>` and both versions are retrievable.

### STORY US-7.8: Backtest Results view

**As a** Priya (Analyst)
**I want** a Backtest Results view showing all 12 events with hit/miss, lead-time, and drill-down to per-event report
**So that** I can inspect any event's replay without running the harness manually.

**Priority**: MVP-Should
**Traces to**: FR-DASH-7, FR-BT-1

**Acceptance Criteria**:
- GIVEN the view loads WHEN rendered THEN 12 rows appear (E1–E12) with directional_hit ✓/✗, lead_time_days, magnitude_in_band ✓/✗.
- GIVEN a row is clicked WHEN drill-down opens THEN the per-event report (facts used, rules fired, LLM output, predicted-vs-actual) is displayed.

### STORY US-7.9: Dashboard requires authenticated access

**As an** Admin
**I want** all dashboard access gated by authentication (Cloudflare Tunnel + Access at MVP)
**So that** the operator's data and review actions are not publicly exposed.

**Priority**: MVP-Must
**Traces to**: FR-DASH-10, NFR-SEC-3

**Acceptance Criteria**:
- GIVEN an unauthenticated HTTP request to the dashboard URL WHEN sent THEN the response is HTTP 401/403 or a redirect to the auth challenge.
- GIVEN an authenticated user WHEN they load the dashboard THEN they access the full UI without additional prompts (until session expiry).

---

## EPIC 8: Alerting

**Goal:** Deliver actionable alerts to the operator's phone via Telegram with SNS→email fallback, without alert fatigue.

### STORY US-8.1: HIGH-confidence published forecast triggers Telegram alert

**As a** Rajesh (Trader)
**I want** every HIGH-confidence (≥ 0.75) forecast that completes human review and is published to fire a `severity=info` Telegram alert with the forecast card link
**So that** I don't have to check the dashboard every hour.

**Priority**: MVP-Must
**Traces to**: FR-ALERT-4, FR-ALERT-1

**Acceptance Criteria**:
- GIVEN a HIGH forecast transitions `pending_review → auto_published` WHEN the transition commits THEN a Telegram message is sent to the configured chat ID within 60 seconds.
- GIVEN the alert WHEN opened THEN it contains commodity, grade, horizon, direction, magnitude, confidence, and a deep-link to the forecast card in the dashboard.

### STORY US-8.2: Ingestion failure alert on 3 consecutive failed runs

**As an** Admin
**I want** a `severity=critical` Telegram alert to fire when any source fails 3 consecutive scheduled runs
**So that** I diagnose a dead source before it causes silent staleness downstream.

**Priority**: MVP-Should
**Traces to**: FR-ALERT-3, FR-ING-13

**Acceptance Criteria**:
- GIVEN a source's last 3 `ingestion_runs` all have `status IN ('failed','partial')` WHEN the alerter runs THEN a Telegram alert fires within 5 minutes with source_id, last_error, and a dashboard link.
- GIVEN the alert has fired WHEN the next run succeeds THEN a `severity=info` "resolved" message fires and the failure counter resets.

### STORY US-8.3: LLM cost overrun alert

**As an** Admin
**I want** a `severity=warn` Telegram alert to fire if daily LLM spend exceeds $8/day (~ $240/month projected)
**So that** an agent loop or rerun bug does not blow the $200/month MVP budget.

**Priority**: MVP-Must
**Traces to**: FR-ALERT-7, NFR-COST-1, NFR-COST-3

**Acceptance Criteria**:
- GIVEN Langfuse or the `llm_calls` table shows cumulative `SUM(cost_usd) > 8` for a UTC day WHEN the alert check runs THEN a Telegram alert fires within 15 minutes.
- GIVEN the alert has fired for the current day WHEN subsequent checks occur THEN no duplicate alert is sent that same day.

### STORY US-8.4: INR/NPR peg break alert

**As a** Rajesh (Trader)
**I want** a `severity=critical` alert if `abs(INR_NPR_rate/100 - 1.60) > 0.02`
**So that** an FX assumption break (A1) that could invalidate cross-currency price comparisons is caught immediately.

**Priority**: MVP-Should
**Traces to**: FR-ALERT-5, A1

**Acceptance Criteria**:
- GIVEN daily NRB forex ingestion completes with rate 1.65 WHEN the alert check runs THEN a Telegram alert fires.
- GIVEN the rate returns to 1.60 ± 0.02 WHEN the next check runs THEN a "resolved" alert fires and the state clears.

### STORY US-8.5: DGFT match alert

**As a** Rajesh (Trader)
**I want** a `severity=warn` alert with the notification URL whenever the DGFT scraper detects a match on HS 0908 / 0910 / 1401
**So that** I get the earliest possible warning on India policy actions.

**Priority**: MVP-Should
**Traces to**: FR-ALERT-6, FR-ING-10

**Acceptance Criteria**:
- GIVEN a DGFT scrape produces a matching notification WHEN the event draft is created THEN a Telegram alert fires within 30 minutes with the DGFT URL.
- GIVEN the same URL WHEN scraped again later THEN no duplicate alert fires (dedup by URL).

---

## EPIC 9: Cost & Observability

**Goal:** Every LLM call is logged with cost/tokens/latency; per-forecast cost is inspectable; kill-switch is one action.

### STORY US-9.1: Log every LLM call with cost + tokens + phase

**As an** Admin
**I want** every LLM invocation logged to `llm_calls` with model, phase, input/output/cache tokens, cost_usd, latency_ms, and trace_id
**So that** I can attribute cost to specific ingestion/forecast runs.

**Priority**: MVP-Must
**Traces to**: NFR-OBS-1, FR-ADMIN-5

**Acceptance Criteria**:
- GIVEN any LLM invocation completes WHEN `llm_calls` is queried THEN a row exists with all mandatory fields populated (model, phase, input_tokens, output_tokens, cost_usd, latency_ms, called_at).
- GIVEN the Langfuse UI WHEN opened THEN the same trace is visible with matching cost breakdown.

### STORY US-9.2: Per-forecast cost breakdown

**As an** Admin
**I want** each published forecast to have a cost breakdown (sum of extract + reconcile + reason + adversarial LLM costs)
**So that** when the daily $8 alert fires I can attribute which forecast(s) drove the spike.

**Priority**: MVP-Should
**Traces to**: NFR-OBS-1, NFR-OBS-2

**Acceptance Criteria**:
- GIVEN a forecast_id WHEN queried through the audit trail THEN the sum of `cost_usd` from all `llm_calls` linked via `called_by_run_id` is retrievable.
- GIVEN the admin dashboard cost view WHEN opened THEN top-10 forecasts by cost for the last 7 days are displayed with links to each forecast card.

### STORY US-9.3: Hard token budget per forecast run

**As an** Admin
**I want** each forecast run capped at 40,000 total input+output tokens, with the run aborting and emitting FLAT with `suppressed_reason='token_budget_exceeded'` if the cap is hit
**So that** no single agent loop can blow through the daily budget.

**Priority**: MVP-Must
**Traces to**: NFR-COST-3

**Acceptance Criteria**:
- GIVEN a forecast run's cumulative token usage reaches 40,000 WHEN the next LLM call is attempted THEN the run aborts, no forecast row is published, and a FLAT tombstone row is written with `suppressed_reason='token_budget_exceeded'`.
- GIVEN the token-budget unit test WHEN executed THEN the abort path is exercised and produces the expected tombstone row.

### STORY US-9.4: Kill-switch to freeze all LLM calls

**As an** Admin
**I want** a single button (or env-var switch) that disables ALL LLM invocations across the pipeline
**So that** during a runaway-cost incident I can stop the bleeding in seconds.

**Priority**: MVP-Should
**Traces to**: NFR-COST-1, §11 Risk R2

**Acceptance Criteria**:
- GIVEN the kill-switch is engaged WHEN any LLM node attempts a call THEN the call is refused and the run marks `status='paused'`.
- GIVEN the kill-switch is engaged WHEN the trader dashboard is opened THEN a prominent banner indicates the paused state.

---

## EPIC 10: Admin & Config

**Goal:** Source registry, grade taxonomy, and event calendar are database-driven and manageable from the UI without redeploy.

### STORY US-10.1: Source Registry CRUD

**As an** Admin
**I want** to list, add, disable, edit-frequency, and view last-run-status for every source through the dashboard
**So that** I disable a broken source in one click without SSH or code changes.

**Priority**: MVP-Must
**Traces to**: FR-ADMIN-1, NFR-MAINT-4

**Acceptance Criteria**:
- GIVEN the Admin view WHEN the Source Registry tab is opened THEN a table of all `sources_registry` rows is shown with `source_name`, `source_url`, `enabled`, `last_success_at`, `last_error`.
- GIVEN Admin clicks Disable on a row WHEN saved THEN `enabled=false` and the next scheduled run for that source is skipped without container rebuild.
- GIVEN Admin adds a new news source row with a mapped adapter class WHEN saved THEN the next scheduled tick includes the new source in the run set.

### STORY US-10.2: Grade taxonomy management

**As an** Admin
**I want** to add, edit, and retire rows in `grade_taxonomy` (grade_code, commodity, country, anchor flag, spread ratio, effective_from/to)
**So that** the FR-EXT-6 unknown-grade queue can be cleared as new legitimate grades surface.

**Priority**: MVP-Should
**Traces to**: FR-EXT-6, §6.3

**Acceptance Criteria**:
- GIVEN the Admin view WHEN the Grade Taxonomy tab is opened THEN all current rows are listed with `effective_from`, `effective_to`.
- GIVEN Admin adds a new grade WHEN saved THEN it becomes available to extraction on the next run, and previously-flagged `unknown_grade_encountered` facts referencing it can be resolved.

### STORY US-10.3: Human Review Actions audit log

**As an** Admin
**I want** every human approve / reject / edit action logged with actor, timestamp, target_type, target_id, action, and note
**So that** I can reconstruct why any forecast, event, or conflict was approved or rejected.

**Priority**: MVP-Should
**Traces to**: FR-ADMIN-3, NFR-OBS-2

**Acceptance Criteria**:
- GIVEN any human review action is submitted WHEN it commits THEN a row is inserted in the audit log with all mandatory fields.
- GIVEN the audit log is queried by (`target_type`, `target_id`) WHEN executed THEN the full history of actions for that entity is returned in chronological order.

### STORY US-10.4: Secrets rotation UI hook

**As an** Admin
**I want** a UI button that triggers AWS Secrets Manager rotation for the Anthropic / Tavily / Voyage / Telegram / Cognito API keys
**So that** I can rotate credentials on a schedule without opening the AWS console.

**Priority**: MVP-Should
**Traces to**: FR-ADMIN-4, NFR-SEC-1, NFR-SEC-5

**Acceptance Criteria**:
- GIVEN Admin clicks Rotate on a secret WHEN triggered THEN Secrets Manager initiates rotation and the action is logged in the audit log.
- GIVEN CloudTrail WHEN inspected THEN the Secrets Manager access event is recorded (NFR-SEC-5).

### STORY US-10.5 [NEGATIVE CASE]: Anthropic API outage triggers Bedrock failover

**As an** Admin
**I want** an env-var switch that fails over LLM calls from Anthropic direct API to AWS Bedrock Claude endpoints
**So that** a full Anthropic API outage does not stop the pipeline.

**Priority**: Post-MVP
**Traces to**: NFR-AVAIL-3, §7 Anthropic dependency row

**Acceptance Criteria**:
- GIVEN the env-var `LLM_PROVIDER=bedrock` is set WHEN the next LLM call is made THEN it routes to Bedrock with identical model IDs (Claude Sonnet 4.6 / Haiku 4.5).
- GIVEN the failover has occurred WHEN the trader dashboard loads THEN a banner indicates the current LLM provider so behavioral changes are visible.
- GIVEN a `LLM_PROVIDER` switch WHEN cost per token is compared THEN it remains within ±10% of the Anthropic direct rate.

### STORY US-10.6: Ingestion runs health panel

**As an** Admin
**I want** an ingestion-runs panel per source × date showing status, rows_ingested, bytes_fetched, and error_message
**So that** when an alert fires I diagnose in the dashboard rather than in CloudWatch.

**Priority**: MVP-Should
**Traces to**: NFR-OBS-3, FR-ALERT-3

**Acceptance Criteria**:
- GIVEN the ingestion-runs panel loads WHEN filtered by (source_id, date range) THEN all matching runs are listed with all fields visible.
- GIVEN a failed run WHEN clicked THEN the raw S3 snapshot of the last attempt (if any) is retrievable via link.

---

## Post-MVP-only stories (deferred)

These are documented for completeness. They map to `requirements.md` §12 (Out of Scope MVP) and to the Fatima persona (post-MVP).

### STORY US-11.1: Public REST API with per-user tokens

**As a** Fatima (institutional user, post-MVP)
**I want** a REST API to fetch forecasts, evidence chains, and backtest reports with per-user tokens
**So that** my firm can integrate `himalayan-arb` signals into internal dashboards.

**Priority**: Post-MVP
**Traces to**: §12 (Out of Scope: Multi-user; API not in MVP)

**Acceptance Criteria**:
- GIVEN a valid per-user token WHEN `GET /forecasts?commodity=large_cardamom&horizon=1w` is called THEN a JSON array of forecasts matching the FR-FCST-1 schema is returned.
- GIVEN an invalid or missing token WHEN the API is called THEN HTTP 401 is returned and no data is leaked.

### STORY US-11.2: Multi-user auth + RBAC

**As a** Fatima (institutional user, post-MVP)
**I want** multiple users at my firm with role-based access (read-only vs override rights)
**So that** analyst-tier users cannot approve HIGH forecasts on their own.

**Priority**: Post-MVP
**Traces to**: §12 (Out of Scope: Multi-user auth)

**Acceptance Criteria**:
- GIVEN a user in `analyst` role WHEN they attempt to Approve a HIGH-confidence forecast THEN the action is refused.
- GIVEN a user in `desk_lead` role WHEN they Approve THEN the action succeeds.

### STORY US-11.3: Manual weekly-price submission form (partner-exporter loop)

**As a** Priya (Analyst)
**I want** a partner-exporter to submit weekly ground-truth Nepal-side prices via a simple form
**So that** the informal-trade blind-spot (R3, A7) has at least one human-in-the-loop attenuator.

**Priority**: Post-MVP
**Traces to**: §11 Risk R3, A7

**Acceptance Criteria**:
- GIVEN a partner submits a weekly price WHEN validated THEN a `price_fact` row is created with `primary_source_id='partner_exporter'` and tier=2.
- GIVEN this fact WHEN it appears in an evidence array THEN the source label makes clear it is a partner submission, not a scraped feed.

### STORY US-11.4: Mobile app

**Priority**: Post-MVP
**Traces to**: §12 (Out of Scope: Mobile app)
Deferred; alerts on Telegram cover MVP mobile UX.

### STORY US-11.5: Additional commodities beyond the three

**Priority**: Post-MVP
**Traces to**: §12 (Out of Scope: Only three commodities)
No turmeric, chilli, tea, or coffee at MVP.

---

## Story counts & MVP-Must breakdown

**Total stories: 63** (57 in-scope for MVP or MVP-Should + 6 documented post-MVP)

**Priority distribution:**
- MVP-Must: **25** (meets ≤ 25 cap exactly)
- MVP-Should: **32**
- Post-MVP: **6**

### MVP-Must breakdown by epic (authoritative)

| Epic | MVP-Must count | Story IDs |
|---|---|---|
| Epic 1 (Ingestion & Freshness) | 4 | US-1.1, US-1.2, US-1.3, US-1.4 |
| Epic 2 (Extraction) | 2 | US-2.1, US-2.2 |
| Epic 3 (Reconciliation) | 2 | US-3.1, US-3.2 |
| Epic 4 (Forecast) | 5 | US-4.1, US-4.2, US-4.3, US-4.4, US-4.7 |
| Epic 5 (Event Calendar) | 2 | US-5.1, US-5.2 |
| Epic 6 (Backtest) | 2 | US-6.1, US-6.2 |
| Epic 7 (Dashboard) | 3 | US-7.1, US-7.4, US-7.9 |
| Epic 8 (Alerting) | 2 | US-8.1, US-8.3 |
| Epic 9 (Cost & Obs) | 2 | US-9.1, US-9.3 |
| Epic 10 (Admin) | 1 | US-10.1 |
| **TOTAL MVP-Must** | **25** | — |

### Prioritisation rationale — what was ruthlessly downgraded to MVP-Should

To meet the ≤ 25 MVP-Must ceiling for a solo-operator MVP on a $200/month budget, the following items were downgraded — each is documented as MVP-Should in its story body and will be picked up in the next iteration:

| Story | Downgrade reason |
|---|---|
| US-1.5 (DGFT direct scrape) | News scrape (US-1.7) often catches DGFT actions within 24–48h; DGFT direct is redundancy, not core. |
| US-1.8 (denylist enforcement) | Enforced by code review + soft config at MVP; formalise later. |
| US-2.3 (unknown-grade flag UI) | Unknown grades ingested into a review flag but manual triage acceptable at MVP. |
| US-2.4 (as_of vs published-date separation) | Single-date at MVP with documented blind-spot; upgrade after V1. |
| US-2.5 (LLM output rejection wiring) | JSON schema validation catches most cases; failure count logged, not alerted. |
| US-3.3 (anchor-grade human gate) | All HIGH-badge forecasts already gated by US-4.4 — redundant belt-and-braces. |
| US-4.5 (5-subscore geometric mean) | A simpler product of freshness × corroboration acceptable at MVP; upgrade later. |
| US-5.3 (human-approve ad-hoc events) | Ad-hoc events remain draft-only until manually promoted; nothing bad happens if slow. |
| US-7.2 (Source Drill-Down UI) | Accessible via direct DB query at MVP; UI is convenience, not correctness. |
| US-7.3 (Review Queue view) | Email-notification workaround acceptable at MVP; queue depth alert covers pathological cases. |
| US-8.2 (ingestion failure alert) | Staleness alert US-1.4 catches most cases in practice. |
| US-10.3 (audit log formalised) | JSON structured logs suffice at MVP for one-person accountability. |

### Negative-case stories included (≥ 3 required)

| Story | Case |
|---|---|
| US-1.4 | Source staleness → dashboard flag + alert (source dies) |
| US-2.5 | LLM output fails JSON schema → rejected, not silently coerced (LLM returns nonsense) |
| US-4.7 | Human rejects a HIGH-confidence forecast (human overrides forecast) |
| US-10.5 | Anthropic API outage → Bedrock failover (external dependency dies) |

Four negative-case stories, exceeding the ≥ 3 requirement.

---

## Traceability & FR coverage audit

Every story above cites explicit FR IDs. The union of cited FRs across all stories was cross-checked against `requirements.md` §4.1–4.11. **FRs not covered by any story** (gap to flag for Workflow Planning / Application Design phases):

| Uncovered FR | Reason acceptable at MVP? | Recommendation |
|---|---|---|
| **FR-ING-6** (NRB Forex daily ingestion) | Partially covered indirectly by US-8.4 (peg alert) which depends on this. | Add MVP-Should story in Ingestion epic during Application Design phase. |
| **FR-ING-8** (Nepal DoC customs data) | Monthly cadence data, not used in 1w/2w forecast — informational only. | Defer to MVP-Should. Nice-to-have data richness. |
| **FR-ING-9** (MoALD annual stats) | Annual reference data. | Defer to MVP-Should. |
| **FR-ING-11** (HimalPress + Nepali Times) | Covered thematically in US-1.7 (Tier-3 news), which is MVP-Should. | Fold into US-1.7 explicitly during Application Design. |
| **FR-ING-12** (Raw S3 snapshot) | Referenced by US-1.1 acceptance criteria but no dedicated story. | Consider adding a "raw payload archival" MVP-Must cross-cutting story. |
| **FR-EXT-7** (Haiku for extraction, tier routing) | Covered as an acceptance criterion inside US-2.1 rather than a dedicated story. | Adequate. |
| **FR-REC-4** (single-source cascade cap) | Covered by US-2.6 (MVP-Should). | Adequate. |
| **FR-FCST-5** (4-layer hybrid explicitly) | Implicitly covered across US-4.1, US-4.3, US-4.5. | Consider explicit acceptance test story if Layer separation matters for QA. |
| **FR-FCST-11** (anti-confusion prompt) | Covered inside US-2.2. | Adequate. |
| **FR-EC-5** (event calendar queryable by window) | Implicit in US-5.1. | Adequate. |
| **FR-EC-6** (Ramadan lunar-adjusted trigger) | Covered by US-5.4 (MVP-Should). | Adequate. |
| **FR-HRG-2** (conflict_flag=true → always human review regardless of confidence) | Not directly covered as a distinct story. | **Gap to flag.** Add during Application Design. |
| **FR-HRG-6** (no automated trading) | Enforced by absence (no code paths) but no story exists. | Adequate — a negative capability need not have a positive story. |
| **FR-BT-3** (rule versioning pinned via effective_at) | Implicit in US-6.2 (point-in-time). | Adequate. |
| **FR-BT-6** (backtest_runs table persistence) | Implicit in US-6.1. | Adequate. |
| **FR-DASH-6** (Grade View) | Covered by US-7.6 (MVP-Should). | Adequate. |
| **FR-DASH-8** (Event Calendar Editor) | Covered by US-7.7 (MVP-Should). | Adequate. |
| **FR-ADMIN-4** (Secrets rotation UI hook) | Covered by US-10.4 (MVP-Should). | Adequate. |
| **FR-ADMIN-5** (LLM cost tracking view) | Covered by US-9.2 (MVP-Should). | Adequate. |

**True gaps requiring new stories in the next phase:**
1. **FR-ING-12** — raw payload archival as a dedicated cross-cutting story (currently only in acceptance criteria).
2. **FR-HRG-2** — conflict-flag forecasts requiring human review regardless of confidence.
3. **FR-ING-6** — NRB Forex ingestion (dependency for US-8.4 peg alert).

NFR coverage is intentionally light in user-stories (NFRs are cross-cutting and typically appear in acceptance criteria and Application Design rather than as user stories). The following NFRs *are* touched via story acceptance criteria: NFR-PERF-2 (US-7.1), NFR-COST-1/3 (US-8.3, US-9.3), NFR-SEC-3 (US-7.9), NFR-OBS-1/2/3 (US-9.1, US-10.6, US-4.7), NFR-MAINT-4 (US-10.1), NFR-AVAIL-3 (US-10.5), NFR-RATE-* (US-1.1, US-1.3, US-1.7).

---

*End of User Stories Document. Awaiting user approval before Workflow Planning phase.*
