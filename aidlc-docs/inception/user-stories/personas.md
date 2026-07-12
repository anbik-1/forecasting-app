# Personas — Nepal Cash-Crop Price Forecasting Agent System (himalayan-arb)

**Version:** 1.0
**Date:** 2026-07-04
**Status:** Draft for approval
**Traces to:** `requirements.md` §3 (Personas & Stakeholders), §1 (Executive Summary), §2.6 (Historical Shocks), §11 (Risks)

---

## ⚠️ MVP context note (read first)

**At MVP, all three primary personas — Rajesh (trader), Priya (analyst/reviewer), and the Admin/Operator — are the same physical person, switching context.** Separating them into three personas is a UX device, not an org-chart claim. The point is that the same human wears three different hats at different moments in a working day:

- **Trader hat (Rajesh):** "I'm about to move capital. Give me the forecast card and get out of my way."
- **Analyst hat (Priya):** "Something in the fact store looks wrong. I need to inspect, resolve conflicts, curate the calendar."
- **Ops hat (Admin):** "The pipeline is broken / cost is spiking / a source has changed. Let me fix it."

Design consequence: the dashboard has three distinct top-level modes (Trader View / Analyst View / Admin View) and one identity behind them. Multi-user auth and RBAC are **out of scope for MVP** (see `requirements.md` §12).

Fatima is documented explicitly as a **post-MVP designed-toward** persona so that MVP data structures (fact-store IDs, evidence chains, forecast JSON schema) do not paint us into a single-user corner.

---

## PERSONA 1 — Rajesh: Solo Arbitrage Trader (PRIMARY)

**Name:** Rajesh Shrestha (persona; represents the actual operator who commissioned the system)
**Role:** Independent cross-border cash-crop trader — Nepal → India
**Justification in requirements:** §3.1 (Primary — Solo Arbitrage Trader), §1 Executive Summary "one solo arbitrage trader — the operator", §2.4 (India single-buyer dependence — the market context Rajesh trades against)

### Background (one paragraph)

Rajesh is a mid-30s Nepali trader based in Jhapa district, ~15 km from the Kakarvitta border crossing. He owns modest working capital (roughly Rs 15–40 lakh NPR revolving; USD $10k–30k equivalent), physically inspects cardamom lots at Birtamod, buys ginger from producer aggregators in Ilam/Panchthar, and occasionally speculates on amriso ahead of Tihar. He sells across the border to Siliguri-based buyers and, less frequently, direct to Panitanki-side re-exporters bound for Delhi Khari Baoli. He has ten years of gut-feel experience: he can tell Bold cardamom from Jumbo Jet by handling a fistful. But he has been burned three times in the last decade — the 2016 ginger crash (Rs 170 → Rs 15/kg, ~90% loss on stored inventory), the 2020 COVID border halt (six weeks of ginger sitting in a warehouse), and the 2018 cardamom collapse (Rs 3,000 → Rs 850/kg over ~6 months). Each time, the news broke on WhatsApp trader groups 24–72 hours after India-side action; by then the market had already priced it in. He is technical enough to run a Streamlit dashboard on a laptop and read a JSON snippet if he has to, but he is emphatically **not** a software engineer. His mental model of "the system" is: *a very well-read intern who reads every price posting, every DGFT circular, and every Kathmandu Post article overnight, then hands me a one-page pre-trade brief in the morning with the receipts.*

### Primary goal

Time buy/sell decisions across the Nepal → India cardamom/ginger/amriso corridor, and get a 24-hour lead on India-side border/quarantine/policy actions that historically caused 60–90% price crashes.

### Key decisions he makes with the system (5–7 concrete)

1. **This week's buy sizing on Bold cardamom at Birtamod** — how many maunds to lift given the current 1w and 2w forecast + confidence + evidence chain, ahead of the Ramadan lead window.
2. **Hold-vs-offload on stored ginger inventory** — is Kakarvitta about to close (per DGFT + news signals)? If confidence ≥ 0.75 on DOWN SHARP within 2 weeks, dump now at Siliguri asks; else hold.
3. **Grade allocation on cardamom lot** — buy more Bold (anchor) or reach for Jumbo Jet / Ordinary given current spread ratios (0.93× / 0.87× ± tolerance)? Are the derived-grade spreads within band, or is the market temporarily mispricing a grade?
4. **Should I skip this week entirely** — is the system emitting FLAT with `system_defers_to_baseline` or `tier1_stale`? If so, no forecast, no trade — go do fieldwork instead.
5. **Cross-check on my own gut** — I already believe the market is going UP; the adversarial second-pass says the counter-argument is materially compelling. Do I still have edge?
6. **Amriso pre-Tihar seasonal call** — is this year's harvest broom-grass window looking bullish or bearish per the monthly seasonal outlook? (Not a weekly call — Amriso is monthly only.)
7. **Emergency reaction to a DGFT/quarantine alert on Telegram** — an alert just hit my phone at 11pm. Open the dashboard, look at the evidence facts (which article, which DGFT PDF), decide whether to send WhatsApp messages to my aggregators tonight or wait for morning.

### Success looks like

- He avoids at least ONE 2016/2020-style position blow-up per year because the system flagged the DGFT/border signal ≥ 24 hours before his WhatsApp groups knew.
- On the 1-week Bold cardamom directional call, his P&L attribution shows the system's forecast direction agreed with his final trade direction ≥ 60% of the time — and when he traded *against* the system's HIGH-badge call, he lost more than half the time.
- He can go from opening the dashboard to "I trust this forecast, capital committed" in ≤ 5 minutes: forecast card → expand evidence chain → 3+ dated facts → one S3 raw HTML link he can eyeball → done.
- The dashboard is his morning newspaper. He opens it before he opens WhatsApp.

### Frustration looks like

- Forecast card shows UP MODERATE with confidence 0.72, but the "evidence" is three articles all citing the same FLCEN Deepak Nepal quote from four days ago (single-source cascade). He can't tell without drilling in; the system should have already penalised this.
- The system published a HIGH forecast on Thursday, he traded it on Friday, and by Monday the direction reversed sharply. On post-mortem, the fact store had a stale Kalimati price flagged `stale_price_suspected=true` that Layer B ignored.
- He opens the dashboard and sees an empty forecast tile for Ginger Dried A because Kalimati has been dark for 6 days but no staleness banner fired.
- Alert fatigue: three Telegram pings in one hour because three low-priority sources failed independently — none of them mattered to him. Now he ignores the next ping, which is the one that mattered.
- The evidence chain drills down to a source snapshot but the raw HTML is a 404 — S3 lifecycle expired the snapshot too early, or the write never happened.
- The system emitted a Bold cardamom forecast citing a Kerala small-cardamom (*Elettaria*) auction as evidence. Species confusion. He loses trust for a month.

### Frequency of use

**Daily.** Every morning ~7am before the border markets warm up. Second check late afternoon after Siliguri auction results post. Third check late evening if a Telegram alert fires. Event-driven surges to hourly during active shocks (DGFT notice, quarantine rumor).

### Technical sophistication

- Comfortable with a browser dashboard, filter controls, tabs, chart tooltips.
- Can read a JSON blob if guided ("this field means…"), but does not want to be handed raw JSON as the primary UX.
- Basic SQL is a stretch — will not write ad-hoc queries. Needs pre-built filters.
- Reads English fluently; occasional Nepali source text needs to render correctly (Devanagari).
- Uses WhatsApp constantly, Telegram willingly, does not use Slack/Discord.
- Runs Windows laptop with Chrome. No dev tools.

### Views / dashboards he most needs (Trader View mode)

- **Forecast Timeline** (FR-DASH-2) — the main tile. Per commodity × grade × horizon: direction badge (UP/FLAT/DOWN), magnitude band (SLIGHT/MODERATE/SHARP/CRISIS), confidence 0–1 with HIGH/MEDIUM/LOW/DEFERRED badge, expandable evidence chain (≥3 dated facts, tiered by source, one-click to raw S3 snapshot).
- **Grade View** (FR-DASH-6) — cardamom Bold vs Jumbo Jet vs Ordinary spreads with anchor-and-spread ratios visualised; flag when derived-grade spread falls outside ±3–4% band.
- **Staleness Banner** (FR-DASH-5) — top-of-page red flag per commodity if Tier-1 signal is past staleness threshold (Cardamom 7d, Ginger 5d, Amriso 30d).
- **Event Calendar (read-only)** — what's active in this forecast window (Ramadan T-30 firing? Cardamom harvest? DGFT draft pending?).
- **Telegram alerts on his phone** (FR-ALERT-*) — the "get out of my way" surface; only fires for staleness, ingestion failure, INR/NPR peg break, DGFT match, HIGH-badge published, cost overrun.

---

## PERSONA 2 — Priya: Analyst / Reviewer (SECONDARY)

**Name:** Priya (persona; represents Rajesh in his "analyst hat" mode)
**Role:** Data reviewer, conflict resolver, event-calendar curator, human-approval reviewer
**Justification in requirements:** §3.2 (Secondary — Analyst / Data Reviewer), FR-HRG-* (Human Review Gate), FR-REC-* (Reconciliation), FR-EC-3/4 (Event Calendar curator role)

### Background (one paragraph)

Priya is the same physical person as Rajesh, but the interaction pattern is completely different. When Rajesh is in trader mode he wants a one-line answer; when he switches to analyst mode he wants to *interrogate* the system's outputs before he trusts them. He does this typically for 30–60 minutes on Sunday afternoons (weekly grooming) and on-demand whenever the review queue accumulates items or a HIGH-badge forecast feels off. He needs the mental discipline of a data journalist: is this claim really supported by two independent sources or is it a cascade of one? Is this "record cardamom exports" article a repeat of last week's Kathmandu Post story or is it new data from Nepal DoC? Is the fact-store's Kalimati price from yesterday actually yesterday's, or is it a reporter re-quoting a two-week-old figure? The whole point of the human review gate is that a well-calibrated human, doing 5–10 minutes of source drill-down per HIGH forecast, catches errors that the LLM's adversarial pass missed.

### Primary goal

Preserve the fact-store's integrity so the trader-mode forecasts can be trusted; resolve conflicts before they poison downstream forecasts; keep the event calendar accurate.

### Key decisions she makes with the system (5–7 concrete)

1. **Approve or reject a pending HIGH-badge forecast** (FR-HRG-1) — the confidence gate says publish, but do the three evidence facts really support it? Is one of them a single-source cascade?
2. **Resolve a reconciliation conflict** (FR-REC-2, FR-DASH-4) — Spices Board Siliguri says Rs 2,150/kg on cardamom Badadana for 2026-07-01; Kathmandu Post quoted Rs 2,350/kg from Birtamod same day. Divergence 9.3%. Which is right, or are both right with wider bounds (Nepal-side premium)?
3. **Promote a draft event to active** (FR-EC-3, FR-HRG-3) — the ingestion agent drafted an event from a DGFT PDF this morning. Is this a real border-quarantine action or is it routine paperwork with no market impact?
4. **Flag a fact as stale/wrong** (FR-EXT-4) — this Kalimati row has `stale_price_suspected=true` because article_published − as_of_date is 34 days. Should it be excluded from forecast evidence entirely, or kept as low-confidence context?
5. **Reject/downgrade a forecast** (FR-HRG-5) — the system is emitting UP MODERATE on ginger, but Priya knows from a WhatsApp group message (not in the system) that Kakarvitta has been slow this week. She overrides the forecast: reject with note.
6. **Curate the event calendar for the coming month** (FR-EC-2, FR-DASH-8) — Ramadan 2027 T-30 fires when? Cardamom harvest window active from which week? Any ad-hoc events to close out?
7. **Investigate why a forecast fired FLAT** (FR-FCST-6, FR-FCST-9) — was it `tier1_stale`, `system_defers_to_baseline`, or `token_budget_exceeded`? Fix the underlying cause (e.g., re-run ingestion, adjust rule set).

### Success looks like

- Zero HIGH-badge forecasts published in the last quarter that the operator later regretted for a reason a 5-minute review would have caught.
- Review queue depth stays ≤ 3 items on a normal day; she can clear it in one sitting.
- The Sunday grooming ritual finishes in under an hour: fact-store spot-check, event calendar tidy, conflicts inbox clean.
- She can trace any forecast back to raw source HTML in ≤ 3 clicks: forecast → evidence array → fact row → S3 raw payload.

### Frustration looks like

- Review queue depth is 12 on Monday morning because the alert on "queue depth > 10 for 48h" (A9) didn't fire until it was already too late.
- Conflict resolution UI requires her to open five tabs to compare four sources side-by-side.
- The AI's proposed conflict resolution rationale is generic ("Source A is more authoritative") without citing which specific facts weighed the decision.
- Event calendar edits are ambiguous — did her edit supersede the old row (FR-EC-4) or overwrite it? Backtest reproducibility broken if the latter.
- She rejects a forecast, but the rejection reason isn't captured cleanly — it's just a free-text note that's not searchable later when she asks "why did we reject the July 5 forecast?"

### Frequency of use

**Weekly (grooming) + event-driven (review queue triggers).** Sunday 60-min ritual + 5–15 min on any weekday when a Telegram review-queue alert fires or a HIGH forecast pends.

### Technical sophistication

Same as Rajesh. However, in this mode she is willing to spend longer on each interaction (5–10 min per review action vs 30 seconds for a trade check). Can read Nepali source text in Devanagari. Willing to click into a raw HTML S3 snapshot and skim it.

### Views / dashboards she most needs (Analyst View mode)

- **Review Queue** (FR-DASH-9) — items pending human approval (forecasts + conflicts + events); Approve/Reject/Edit single-action per row; shows AI's proposed decision + evidence chain + time-in-queue.
- **Conflicts Panel** (FR-DASH-4) — open/ai_proposed/pending_human conflicts with disputing fact IDs side-by-side.
- **Source Drill-Down** (FR-DASH-3) — searchable/filterable `price_facts` table; every row links to raw S3 snapshot.
- **Event Calendar Editor** (FR-DASH-8) — list + diff + approve workflow for recurring and ad-hoc events; version history visible.
- **Forecast Audit Trail** (NFR-OBS-2) — per forecast_id, the full trail: input facts, active events, rules fired, LLM prompts, adversarial pass output, reconciliation decision.

---

## PERSONA 3 — Admin / Operator (TERTIARY)

**Name:** Admin (persona; represents Rajesh in his "ops hat" mode)
**Role:** Keeps the pipeline running — source registry, cost, secrets, incident triage
**Justification in requirements:** §3.3 (Tertiary — Admin / System Operator), FR-ADMIN-* (Admin views), FR-ALERT-3 (ingestion failures), NFR-MAINT-1 (solo-operator maintainability)

### Background (one paragraph)

The Admin persona surfaces when something breaks or something needs to be changed at the infra/config layer. The core discipline (NFR-MAINT-1) is that the operator is *part-time* on this — he has a day job as a trader, not as a devops engineer. That means the ops surface has to be radically simple: a source registry CRUD screen where he can disable a broken source with one click, a Langfuse dashboard for LLM cost, a runbook of ≤ 5 pages, and CDK deploys via `git push` (NFR-MAINT-2/3). He is NOT going to SSH into a Fargate task. He is NOT going to read CloudWatch log group JSON. When something goes wrong at 10pm — a source went dark, an LLM cost spike happened, the review queue is stuck — he needs a Telegram alert with a link, and one dashboard action to remediate.

### Primary goal

Keep the pipeline running with ≤ 30 minutes of ops effort per week under normal operation, and ≤ 2 hours to remediate any single incident.

### Key decisions he makes with the system (5–7 concrete)

1. **Disable / re-enable / retire a source** (FR-ADMIN-1) — Kalimati has failed 3 consecutive runs (alert fired). Is the site down for a few hours, or has it rebuilt to full-SPA (A11)? Disable, investigate, decide re-enable vs replace.
2. **Add a new source without redeploy** (NFR-MAINT-4) — a new Nepali news site started covering cardamom trade; add a row to `sources_registry`, wire up an adapter class, hot-load.
3. **Throttle LLM spend when cost alert fires** (FR-ALERT-7) — daily spend crossed $8. Was it a bug (agent loop, forecast rerun) or a legitimate load spike (event day)? Fire the kill-switch if bug; whitelist the day if legitimate.
4. **Add / update a grade taxonomy entry** (FR-EXT-6, §6.3) — Kathmandu Post used a new grade name "Bold Special" the system flagged as `unknown_grade_encountered`. Is this a real grade to add, a synonym for Bold, or a typo?
5. **Trigger a secrets rotation** (FR-ADMIN-4, NFR-SEC-1) — Anthropic API key is 90 days old; rotate via the UI hook.
6. **Investigate an ingestion failure** (FR-ALERT-3) — Spices Board scraper failing for 3 days; is the URL structure changed? Check S3 raw snapshots (FR-ING-12) to see what HTML we actually got back; patch the parser.
7. **Trigger the failover path** (NFR-AVAIL-3) — Anthropic API is down for the third hour today; flip env var to route to Bedrock Sonnet 4.6; verify forecasts continue.

### Success looks like

- Total AWS + Anthropic + third-party bill for MVP month ≤ $200 (NFR-COST-1) with no unpleasant surprises.
- Ingestion pipeline uptime ≥ 95% over any 30-day window (NFR-AVAIL-1).
- Zero secrets in code / images / logs (NFR-SEC-1).
- Any incident he responds to at 10pm resolves in one action from Telegram alert → dashboard → click.
- Cold-recreate stack in a fresh AWS account works from `cdk deploy` in ≤ 30 minutes (NFR-MAINT-2).

### Frustration looks like

- LLM cost alert (FR-ALERT-7) fires at $8/day threshold, but no per-forecast cost breakdown means he has no idea which forecast run(s) blew the budget. Has to grep Langfuse manually.
- Source registry UI shows "last_error" as a truncated string; the actual stack trace is only in CloudWatch. He has to leave the dashboard to diagnose.
- Adding a new source adapter requires a container rebuild despite NFR-MAINT-4 promising otherwise.
- Bedrock failover works but silently changes model version, changing forecast behavior mid-day without any indicator in the dashboard.
- 3 Telegram alerts in one evening for the same underlying cause (source dark → forecasts fall back → staleness alerts fire) — the alerting layer isn't correlating.

### Frequency of use

**Event-driven** (only when alerts fire) + **~30 min/week grooming** (cost review, source registry health check).

### Technical sophistication

- Comfortable with `git push` and reading `cdk deploy` output.
- Willing to read a CloudWatch log line if the dashboard sends him there directly.
- Can flip an env var (secrets manager rotation, Bedrock failover switch).
- Does NOT write Terraform, does NOT touch VPCs manually, does NOT SSH.
- Uses Langfuse UI as-is (does not customise).

### Views / dashboards he most needs (Admin View mode)

- **Source Registry Management** (FR-ADMIN-1, FR-DASH-*) — list/add/disable/edit-frequency/view-last-run-status per source.
- **Ingestion Runs Panel** (NFR-OBS-3) — per source × date, success/partial/failed rows with row-count and byte-count and error message; link to raw S3 snapshot.
- **LLM Cost Dashboard** (FR-ADMIN-5, NFR-OBS-1) — daily/weekly/monthly $ split by model (Sonnet 4.6 vs Haiku 4.5) and phase (extract vs reconcile vs reason vs adversarial); Langfuse embedded.
- **Alerts Config Panel** — thresholds for FR-ALERT-2/3/4/5/6/7 tuneable; on/off per alert type.
- **Human Review Actions Audit Log** (FR-ADMIN-3) — every approve/reject/edit action with actor/timestamp/target — because he *is* the auditor of last resort.
- **Secrets Rotation UI Hook** (FR-ADMIN-4).

---

## FUTURE PERSONA — Fatima: Institutional Buyer / Trading-Desk User

> **Status: OUT OF MVP. Designed-toward only.** This persona exists in the personas document because MVP-era architectural decisions (fact-store IDs as stable URIs, forecast JSON schema, evidence chains, no PII, immutable ledger) should not paint the system into a single-user corner. If `himalayan-arb` graduates from solo-operator tool to small-team analytics service, Fatima is the persona that emerges. **She is not a design driver for MVP features.** Multi-user auth, RBAC, portfolio-level dashboards, and institutional-grade compliance surfaces are explicitly deferred to post-MVP (see `requirements.md` §12).

**Name:** Fatima Al-Sayed (persona)
**Role:** Junior trader / analyst at a small commodities trading desk (agricultural specialty spices — cardamom, saffron, black pepper)
**Justification in requirements:** §12 (Out of Scope MVP: Multi-user auth), NFR-AVAIL-2 (production-hardened tier), NFR-SEC-2 (no PII by design — preserves optionality), and the general design principle that fact-store IDs and evidence chains are stable enough for external consumption.

### Background (one paragraph)

Fatima works at a small trading desk in Dubai or Singapore that trades physical spice cargos. Her firm might be a client of a mature version of `himalayan-arb`, subscribing for Nepal cardamom directional intelligence to complement their existing India/Guatemala/Sri Lanka coverage. She is a college-educated commodity analyst — reads research reports, uses Bloomberg / Refinitiv, understands technical vocabulary like Brier scores and hit-rates. She does NOT physically handle cardamom lots. She trades on financial exposure only. Her interaction with the system is programmatic (API pulls into her firm's dashboards) plus occasional deep-dive review of evidence chains when a forecast surprises her desk.

### Primary goal (post-MVP)

Integrate Nepal-side directional signals into her desk's existing spice-trading workflow, with auditable evidence chains for compliance and post-trade analysis.

### Key decisions she would make with the system (5–7 concrete)

1. **Consume 1w/2w Nepal cardamom Bold forecast into her firm's exposure model** — via API, not UI.
2. **Post-trade compliance:** produce an audit trail showing that a trade decision was informed by dated, cited evidence from a documented data source.
3. **Backtest calibration check:** is this system's out-of-sample hit rate consistent with its stated 60–68% band? If it drifts below 55%, cut subscription.
4. **Compare Nepal signal to India-side Spices Board signals from her existing feeds** — treat `himalayan-arb` as the specialist Nepal-arbitrage lens, not as the primary India signal.
5. **Request evidence drill-down** on any HIGH-badge forecast her desk actioned that later reversed.
6. **Subscribe / unsubscribe grades** — pay for Cardamom Bold only; ignore Amriso.
7. **Multi-user access management** at her firm — three analysts on read-only, one desk lead on override rights.

### Success looks like

- API SLA ≥ 99.5% uptime, p99 latency ≤ 500ms on forecast fetch.
- Backtest report she can drop into her firm's compliance folder unedited.
- Evidence chains resolvable 12+ months after the forecast was published (i.e., FR-FS-3 five-year retention actually works in practice).
- Multi-user login with per-user audit trail.

### Frustration looks like

- Solo-operator UI cruft leaking into the API contract.
- No SLA guarantees; a single-AZ MVP-tier system with 95% uptime is unacceptable.
- Forecast schema changes without versioning break her firm's integrations.
- Evidence chain drills to a broken S3 link after 90 days.

### Frequency of use

**Daily programmatic** (API pull into internal dashboards). **Weekly manual** (deep-dive review). **Monthly** (calibration review meeting).

### Technical sophistication

- Fluent in Python / SQL / API integration.
- Reads JSON natively; API is her primary interface.
- Institutional compliance mindset — every claim needs a citation.
- Comfortable with rate-limited paid API access.

### Views / dashboards she would most need (post-MVP)

- **Public REST/GraphQL API** with per-user tokens and rate limits.
- **Forecast Timeline (read-only, filterable, exportable)** with API-key auth.
- **Evidence Chain drill-down** exposed via API (`GET /forecasts/{id}/evidence`).
- **Backtest Reports** as downloadable PDFs / CSVs.
- **RBAC-aware view** (read-only vs override rights per user).

### Why we document her now, not later

Because if the MVP fact-store IDs are ephemeral, if the forecast JSON schema isn't versioned, or if evidence chains break after 90 days, we cannot ever ship a Fatima-tier product. Preserving those affordances at MVP costs almost nothing; retrofitting them later is expensive. **Design implication for MVP:** FR-FS-3 (5-year retention), FR-FS-5 (stable fact URIs), FR-FCST-1 (versioned JSON schema), NFR-SEC-2 (no PII) are non-negotiable — they are Fatima's insurance policy.

---

## Cross-persona summary

| Aspect | Rajesh (Trader) | Priya (Analyst) | Admin | Fatima (post-MVP) |
|---|---|---|---|---|
| **Same physical person at MVP?** | Yes | Yes | Yes | **No** |
| **Frequency** | Daily (≥1×/day) | Weekly + event-driven | Event-driven + weekly grooming | Daily programmatic |
| **Interaction depth** | 30s – 5 min per session | 5–10 min per action | 2–5 min per incident | API-driven, batched |
| **Primary surface** | Forecast Timeline + Grade View | Review Queue + Conflicts Panel | Source Registry + LLM Cost | REST API |
| **Alert channel** | Telegram (fast, phone) | Telegram (queue depth) | Telegram (incident) | Webhook / API |
| **Trust anchor** | Evidence chain drill-down in one click | Fact-store audit trail + point-in-time replay | Ingestion runs log + cost breakdown | Backtest reports + API SLA |
| **Failure mode that kills the persona** | Alert fatigue / stale forecast trusted | Cascade single-source approved as high-confidence | Cost blowout undiagnosed | Schema break without versioning |

---

*End of Personas Document. Awaiting user approval before User Stories are enacted.*
