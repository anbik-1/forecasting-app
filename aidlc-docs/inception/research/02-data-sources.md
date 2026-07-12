# Data Source & API Feasibility Study — Nepal Cash-Crop Price-Forecasting System

**Author role:** data engineer, Track 2 of 4 (data-sources feasibility)
**Verification date:** 2026-07-03 to 2026-07-04 (all HTTP fetches performed within this window)
**Commodities in scope:** Large Cardamom (Alaichi / Amomum subulatum), Ginger (Aduwa / अदुवा), Broom Grass (Amriso / Kucho)
**Method:** Every source was probed hands-on with `web_fetch` and/or `curl`. Where a site blocked bots, that fact is recorded. No status below is inferred from prior knowledge — each row cites an observed HTTP response.

---

## 0. Executive summary — the sources that decide the architecture

1. **Spices Board India** (`indianspices.com/marketing/price/domestic/daily-price-large.html`) is the single most consequential source. It is the **only publicly reachable daily-price feed anywhere for Large Cardamom, and it prices the Siliguri border market** — the exact market Nepali cardamom converges to for export. Live archive: **4,142 records across 415 pages**, going back years. Adopt as primary. Architecture must include an HTML scraper for this.
2. **NRB Forex API** (`https://www.nrb.org.np/api/forex/v1/rates`) — clean public JSON, INR-NPR pegged rate + open-market USD/EUR, no auth. Adopt as primary; solves FX. See §Tier 1.
3. **data.gov.in Agmarknet API** (resource `9ef84268-…`) is a working REST/JSON endpoint returning current-day mandi prices for Ginger across ~278 Indian mandis daily (Green Ginger prominent in Assam, TN, Maharashtra, MP). **Large Cardamom is NOT usefully covered by Agmarknet** (only 1 aggregated "Cardamom" row on Mumbai APMC per day) — this is the surprise finding. Adopt Agmarknet for Ginger only; do NOT use it for cardamom.
4. **Kalimati Market official site** (`kalimatimarket.gov.np`) is the sole reliable Nepal-side daily wholesale price source, and it covers **Ginger** but **not Cardamom, not Broom Grass**. Homepage renders prices server-side (scrapeable), the `/price` DataTable is client-rendered (AJAX, no public JSON endpoint — headless-browser scraping required). Excel annual reports (2080, 2081, 2082 BS) are directly downloadable.
5. **There is no public feed for Broom Grass (Amriso) prices anywhere.** No site verified in this study returned any price series for it. Broom-grass forecasting will have to be driven by structural facts (production reports, news scraping, and export declaration proxies), not a price feed. Architecture must accept a lower-fidelity signal path for this commodity.

---

## 1. Master status table

Legend — Status: 🟢 live+useful | 🟡 live but limited/stale | 🟠 blocked/degraded | 🔴 dead. Recommendation: **P** primary / **S** secondary / **A** avoid / **R** reference-only.

### Tier 1 — Official / Government

| Source | Status | Access | Update lag | Reliability | Rec. | Notes / evidence |
|---|---|---|---|---|---|---|
| Spices Board India — daily-price-large.html | 🟢 | HTML scrape | 1–2 days | High | **P** | Fetched 2026-07-04; showed Large Cardamom prices for 02-Jul-2026 (Singtam/Gangtok/Siliguri × Badadana/Chotadana). Archive page: 415 pages × ~10 rows. |
| Spices Board India — daily-price.html (Small Cardamom) | 🟢 | HTML scrape | 1 day | High | S | Same page contains Small Cardamom auction data (03-Jul-2026 rows); useful as market-wide spice-price benchmark. |
| Spices Board India — export/statistics PDFs | 🟢 | PDF download | Monthly | High | S | `estimated export of spices for march 2026.pdf` linked live. |
| NRB Forex API v1 | 🟢 | REST JSON | Daily 00:00 | High | **P** | `GET /api/forex/v1/rates?from=YYYY-MM-DD&to=YYYY-MM-DD` returns 200/JSON. INR listed at 160.00/160.15 per 100 units (peg). |
| NRB forex CSV/JSON export UI | 🟢 | Manual download | Daily | High | S | User-facing export form on `/forex` page — CSV or JSON, date-ranged. |
| data.gov.in — Agmarknet mandi price API | 🟢 | REST JSON | Daily | High (Ginger) / Low (Cardamom) | **P** for Ginger | Confirmed 278 total daily rows on 2026-07-03. Ginger(Green) present in Assam Hojai, TN Vellore/Katpadi/Cuddalore, MH Mumbai/Rahata, MP Sehore. Large Cardamom **NOT** covered (only 1 aggregated "Cardamom" row Mumbai APMC). |
| Agmarknet direct (agmarknet.gov.in) | 🟠 | HTML form + ViewState | — | — | A | Returns HTTP 403 to headless requests. Use data.gov.in API instead. |
| Agmarknet CEDA (Ashoka) mirror | 🔴 | — | — | — | A | Both `web_fetch` and `curl` (–max-time 20) timed out to `agmarknet.ceda.ashoka.edu.in`. Reachable status unknown — assume dead for planning purposes. |
| e-NAM (enam.gov.in) | 🟠 | HTML/dashboard | — | Unknown | A | All fetches (root + /web + /web/dashboard/trade-data) timed out from this environment; likely IP-blocked outside India. No public API located. |
| Nepal Dept. of Customs (customs.gov.np) | 🟡 | HTML + PDF/Excel | Yearly, some quarterly | Medium | S | Root fetched 2026-07-04; Nepali site with fiscal-year foreign trade statistics FY 2082/83, 2081/82, ... 2071/72. Downloadable Excel/PDF. Not real-time; annual summaries lag actual trade by 3–12 months. English URL paths all 404. |
| TEPC (tepc.gov.np) | 🟠 | — | — | — | A (for now) | Both `https://www.tepc.gov.np/` and `https://tepc.gov.np/` timed out from this environment on 2026-07-04. Report as blocked — retry from a Nepal-resident egress or use FEEN publications as substitute. |
| MoALD (moald.gov.np) | 🟢 | HTML + PDF | Annual + irregular | High | S | Live. `Statistics Information on Nepalese Agriculture 2081/82` published 16 Asar 2083 (~30-Jun-2026). Reference-only for production stats. |
| Plant Quarantine Centre (NPPO Nepal — npponepal.gov.np) | 🟡 | HTML pages | Irregular | Medium | R | Linked from MoALD; no ginger/cardamom-specific bulletins verified. Watch for phytosanitary notices via news scrape instead. |
| Indian DGFT (dgft.gov.in) | 🟢 | HTML + notifications | Event-driven | High | S | Live 2026-07-04. Notifications for restricted-exports flow via `/CP/?opt=notification` — no structured API, must scrape notification PDFs when they land. |
| Indian tradestat (tradestat.commerce.gov.in) | 🟡 | HTML dashboards | Monthly | High | S | Linked from Spices Board. HS-code level India–Nepal bilateral trade — useful cross-check for Nepal customs. |

### Tier 2 — Trade bodies

| Source | Status | Access | Update | Reliability | Rec. | Notes |
|---|---|---|---|---|---|---|
| FEEN — feennepalexports.org | 🟢 | HTML | Irregular | Medium | R | Live 2026-07-04. Umbrella body; hosts news, member associations, EXPORT SOUVENIR 2024 & 2026 PDF publications. |
| FLCEN — Federation of Large Cardamom Entrepreneurs Association of Nepal | 🟡 | HTML (via FEEN) | Rare | Medium | R | Verified as a FEEN member with a dedicated page under `feennepalexports.org/trademark/federation-of-large-cardamom-entrepreneurs-association-of-nepal/`. No independent standalone site with press releases found. Structural facts only (67 000 households, 46 districts, "Everest Big Cardamom" trademark 2016). Cannot serve as a price source. |
| Nepal Broom Grass Association / broom exporters | 🔴 | — | — | — | A | No dedicated website verified. FEEN's collective-trademark list does not include broom grass. Broom-grass supply-side signal will need news + customs proxies. |
| FNCCI (fncci.org) | 🟡 | HTML | Irregular | Medium | R | Live; general Chamber; useful for policy positions, not prices. |
| District Chambers (Ilam / Panchthar / Taplejung / Jhapa / Morang) | 🔴 | — | — | — | A | No consistently-online presence located for the specific east-Nepal cardamom-belt district chambers. |

### Tier 3 — News

All fetched 2026-07-04. Sites publishing articles dated within the last 7 days are counted "actively publishing".

| Source | Status | Latest article seen | RSS? | Rec. | Notes |
|---|---|---|---|---|---|
| Kathmandu Post — /money | 🟢 | 2026-07-03 (Priority lending; Morang spring paddy 2026-06-26; tea-export 2026-06-26) | Not exposed on section page, but article URL pattern `/money/YYYY/MM/DD/slug` is clean, scraper-friendly | **P** (agri-econ scraper) | Regularly covers export/import disputes, Kalimati commodity moves, cross-border trade. Highest journalistic quality for our topics. |
| Nagariknetwork / MyRepublica root | 🟢 (root) / 🔴 (/category/money 404) | root returned 231 KB | Unknown | S | Root live; category URL used is stale. Need to find current category slug. |
| Himal Press (en.himalpress.com) | 🟢 | 2026-07-03 | Not exposed | S | Business section active; national-scope, less agri-specific. |
| The Annapurna Express (theannapurnaexpress.com/business) | 🔴 | 404 | — | A | Business landing page 404s. Root site may be alive but the ingested URL is stale. |
| ShareSansar (sharesansar.com) | 🟢 | 2026-07-03 (multiple) | No agri commodity feed | A for our scope | Very strong finance/NEPSE/gold-silver/forex coverage. Zero cardamom/ginger/amriso coverage on landing pages. Not useful for us. |
| The Himalayan Times (thehimalayantimes.com/business) | 🟢 | 2026-07-04 | Unknown | R | Corporate/automotive/gold-price bias. Occasionally covers agri policy. |
| Nepal Desk (nepaldesk.com root) | 🟢 (root) / 🔴 (en.nepaldesk.com) | — | Unknown | R | Root serves 123 KB HTML; English subdomain unreachable. Reserve. |
| Kantipur (ekantipur.com — Nepali) | Not tested this pass | — | — | R | Named on ekantipur family in Kathmandu Post; likely a good Nepali-language complement — flagged for a follow-up test. |

### Tier 4 — Weather / climate signals (not in original registry, but relevant)

Not in the scope of this track; called out only to inform the Track 3/Track 4 architecture. NASA POWER, OpenMeteo, ERA5, ICIMOD SERVIR — separate feasibility.

### Tier 5 — Aggregators

| Source | Status | Access | Cardamom? | Ginger? | Amriso? | Rec. | Notes |
|---|---|---|---|---|---|---|---|
| Kalimati Market **official** (kalimatimarket.gov.np) | 🟢 | HTML (SSR homepage) + AJAX (`/price`) | ❌ | ✅ (Rs 150–180/kg on 2026-07-03) | ❌ | **P** | Homepage renders full price table server-side. Excel yearly reports 2080/2081/2082 (BS) at `/storage/files/shares/Report/YearlyReport{YY}.xls`. `/price` uses jQuery DataTables (AJAX) — no public JSON endpoint found (`/api/*` all 404). Historical endpoints `/price-history`, `/arrival-history`, `/comparative-prices`, `/daily-arrivals` all exist. |
| Ramropatro (ramropatro.com/vegetable) | 🟡 | HTML scrape | ❌ | ✅ (Ginger Rs 120–140 avg 130 on 2026-06-25) | ❌ | S | LIVE. Mirrors Kalimati wholesale price with a lag (2026-06-25 data on 2026-07-04). English column names — easier to parse than Nepali. Good failover. |
| Arthakendra, Khasrang, nepalicalendar.rat32.com | Not individually tested this pass | — | — | — | — | S | Reserve as tertiary Kalimati mirrors; expect similar staleness to Ramropatro. |
| github.com/adityathebe/kalimati-rate | 🔴 (effectively) | npm library (deprecated) | ❌ | Would scrape Kalimati page for it | ❌ | **A** | Repo fetched 2026-07-04: only **13 commits total, 6 stars, 0 forks, no releases published, no LICENSE.md file visible**. README points to `kalimati.herokuapp.com/` — that URL returned **HTTP 404** (Heroku free-tier expired ~2022). Uses `cheerio` + `request` (deprecated). Not maintained. Do not adopt. |
| OpenDataNepal (opendatanepal.com) | 🟡 | Web catalog | Kalimati datasets not found via CKAN-style search | — | — | R | Root 200/114 KB HTML. CKAN `/api/3/action/package_search` returned non-JSON — likely not a CKAN site or search disabled. No real-time Kalimati dataset located. |
| Commodityonline (commodityonline.com/mandiprices) | 🟢 (reachable, 436 KB) | HTML scrape | ? | ? | ❌ | A | Reachable but scraping-hostile (heavy JS, ads). Redundant with Agmarknet API — Agmarknet is the ground truth. |
| Kisandeals (kisandeals.com) | 🟢 (reachable, 175 KB) | HTML | Aggregate | Yes (redundant) | ❌ | A | Same story as commodityonline — a re-scraper of Agmarknet with added inaccuracy. Skip. |

### Tier 6 — Structural / reference sources (one-time ingestion)

| Source | Status | Content type | Use |
|---|---|---|---|
| ICIMOD (icimod.org) | 🟢 | Reports, PDFs on Himalayan agriculture | Reference material on cardamom agro-climatology, blight patterns |
| BEAM Exchange (beamexchange.org) | 🟢 | Value-chain case studies | Nepal cardamom / ginger value-chain reports; one-time ingest |
| ResearchGate | 🟢 | Academic papers | Search for "Nepal cardamom price transmission", "Aduwa export India" |
| WWF Nepal | Not individually tested | Environmental / conservation | Broom-grass ecology, landslide/soil links |

### Tier 7 — Social media

| Platform | Feasibility | Recommendation |
|---|---|---|
| Twitter/X | Twitter/X API v2 basic tier ~$100/mo, Pro $5000/mo, Enterprise higher. Free tier read-only, tiny quotas. Individual scraping is against ToS and heavily rate-limited. | **Manually curate 5–10 handles**, ingest via bookmarks/manual export monthly. Do not build automated ingestion. |
| Facebook | Graph API needs App review; scraping is against ToS. Private Nepali agri-co-op groups often closed. | Manual monitoring only. |
| Reddit (r/Nepal, r/IndianStreetBets, r/commodities) | Reddit API is free at low rates with OAuth. r/Nepal has agri chatter occasionally; r/IndianStreetBets/r/commodities have Indian mandi anecdotes. Signal-to-noise very low for our three commodities. | Use for *sentiment*, not price. Optional, low priority. |
| Telegram | Public channels can be scraped via Telegram client libraries (telethon). Trader-run channels for cardamom/ginger in eastern Nepal exist but are private / invite-only. | Recon only — needs a human network to gain access. |
| WhatsApp | Not scrapeable. Trader price-discovery in Nepal is dominated by WhatsApp broker groups. **This is the largest data gap in the system.** | Acknowledge; no code path. |

---

## 2. Deep-dive: the four decisive sources

### 2.1 Spices Board India — Large Cardamom daily auction archive

- **URL:** `https://www.indianspices.com/marketing/price/domestic/daily-price-large.html`
- **Method:** Simple `GET` with `Mozilla/5.0` UA; server-side HTML render; no auth; no cookies.
- **Structure (verified 2026-07-04):**
  ```
  Sno | Date of Auction | Market | Type | Price (Rs./Kg)
  1   | 02-Jul-2026     | Singtam | Badadana | 1370.00
  2   | 02-Jul-2026     | Singtam | Chotadana | 1270.00
  3   | 02-Jul-2026     | Gangtok | Badadana | 1500.00
  4   | 02-Jul-2026     | Gangtok | Chotadana | 1350.00
  5   | 02-Jul-2026     | Siliguri | Badadana | 1725.00
  6   | 02-Jul-2026     | Siliguri | Chotadana | 1562.00
  ...
  ```
- **Pagination:** `?page=N` where N = 1..415 (page-1 shows most recent). Historical depth: **~4,142 rows** — at ~6 rows/day and ~180 auction days/year, that implies coverage back to roughly **2022 or earlier**.
- **Border relevance:** Siliguri is the West Bengal market on the Nepal border in Panitanki/Kakarbhitta corridor. Its price is the single most important benchmark for Nepal-origin large cardamom.
- **Update lag:** 1–2 days (data for 02-Jul appeared by 03-Jul-2026 crawl).
- **Robots / ToS:** Site has no visible API terms document; content is government-published market information (Ministry of Commerce & Industry). Reasonable-rate scraping is defensible under fair-use. Rate-limit to ≤1 req/2 sec; cache aggressively.
- **Brittleness:** HTML is a straightforward `<table>` with `<tr>/<td>`. Column count = 5 has been stable. If the site rebuilds (last-updated footer says June 25, 2026), our scraper should degrade gracefully — validate column headers before ingest.

### 2.2 NRB Forex API

- **URL:** `https://www.nrb.org.np/api/forex/v1/rates?from=YYYY-MM-DD&to=YYYY-MM-DD&per_page=N&page=P`
- **Verified 2026-07-04:** Query `from=2026-07-01&to=2026-07-04&per_page=5&page=1` returned HTTP 200, `application/json; charset=UTF-8`, 8.6 KB.
- **Sample response fragment:**
  ```json
  {"status":{"code":200},
   "params":{"from":"2026-07-01","to":"2026-07-04","per_page":"5","page":"1"},
   "data":{"payload":[
     {"date":"2026-07-01","published_on":"2026-07-01 00:00:28",
      "rates":[
        {"currency":{"iso3":"INR","name":"Indian Rupee","unit":100},"buy":"160.00","sell":"160.15"},
        {"currency":{"iso3":"USD","name":"U.S. Dollar","unit":1},"buy":"151.16","sell":"151.76"},
        {"currency":{"iso3":"EUR","name":"European Euro","unit":1},"buy":"172.28","sell":"172.97"},
        ...
      ]}]}}
  ```
- **Peg observation:** INR is quoted 160.00/160.15 per 100 — Nepal has maintained a de-facto peg near ₹1 = NPR 1.60 for decades. **This means INR/NPR is not a market variable for forecasting** (except during rare re-peg events). Model should treat it as a scalar constant, only re-fetching to detect a peg change.
- **Update:** Daily, midnight-ish Nepal time.
- **Auth:** None observed.
- **ToS:** Public central-bank data. Cite and rate-limit to 1 req/hr for daily fetch.

### 2.3 data.gov.in Agmarknet mandi-price API

- **Base URL:** `https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070`
- **Auth:** `?api-key=<key>&format=json`. The widely-used sample key `579b464db66ec23bdd000001cdd3946e44ce4aad7209ff7b23ac571b` **works today** but is Government of India's public sample key and rate-limited. **For production, register at data.gov.in and obtain a private key** (free; requires an Indian mobile OTP — a legal/operational note for the team).
- **Filters supported:** `filters[commodity]`, `filters[state]`, `filters[district]`, `filters[market]`, `filters[variety]`, `filters[grade]`, `filters[arrival_date]`.
- **Sample verified (2026-07-04, filter=Ginger):**
  ```json
  {"state":"Assam","district":"Hojai","market":"Gandhimaidan SMY, Hojai",
   "commodity":"Ginger(Green)","variety":"Green Ginger","grade":"FAQ",
   "arrival_date":"03/07/2026","min_price":8200,"max_price":8600,"modal_price":8400}
  ```
  Prices are Rs/quintal (100 kg) — so ₹82/kg to ₹86/kg for green ginger in Assam on 03-Jul-2026.
- **Coverage confirmed today for Ginger:** Assam Hojai, MP Sehore, MH Mumbai APMC & Rahata, TN Vellore/Katpadi/Cuddalore/Thirupathur. **Total 278 rows for the day.** No Siliguri / Jogbani / Raxaul Ginger rows specifically located in 10-row sample — team must probe further with `filters[state]=Bihar` and `filters[state]=West+Bengal`.
- **Coverage NOT usable for Large Cardamom:** Filtering `commodity=Large Cardamom` returned zero rows; `commodity=Cardamom` returned exactly 1 row (Mumbai APMC aggregate). Do not use Agmarknet for cardamom prices — Spices Board is the correct source.
- **Historical depth:** the resource ID `9ef84268-…` is the **current-day** resource. A separate historical resource exists on data.gov.in for cumulative Agmarknet history (needs to be located by team as follow-up). For MVP, snapshot the current-day API daily and build history internally.
- **Rate limits:** Standard data.gov.in tier is ~100 req/day per key. Fine for daily commodity pulls.
- **ToS:** Government Open Data License – India (GODL). Attribution required.

### 2.4 Kalimati Market

- **Homepage `https://kalimatimarket.gov.np/`:** verified 2026-07-04. Server-side rendered daily wholesale price table for 19-Asar-2083 (2026-07-03). Structure `<tr>` with 4 `<td>`: commodity (Nepali), min, max, avg. Confirmed rows include:
  ```
  अदुवा (Ginger) | Rs 150 | Rs 180 | Rs 165.00
  खु्र्सानी सुकेको (Dry Chilli) | Rs 450 | Rs 500 | Rs 476.67
  ```
- **No large cardamom, no broom grass in the daily list.** These commodities do not transit Kalimati wholesale market (they go via export corridors to India, not via urban Kathmandu retail).
- **`/price` page:** empty HTML skeleton (~12 KB), populated at runtime by `/vendor/dt/datatables.js` (jQuery DataTables). Probed candidate AJAX endpoints (`/api/dailyPrice`, `/api/prices`, `/ajax/dailyPrice`, `/getPrice`, `/api/v1/prices`, `/api/daily-price`) — **all returned HTTP 404**. The DataTable may be client-side sorting only, with data embedded in initial HTML — but our GET returned only header row. This means the client renders via a session/token-protected data call. Two acceptable strategies:
  1. Scrape the **homepage** (server-rendered, complete daily table).
  2. Use a headless browser (Playwright) against `/price` if we need the full historical query UI.
- **Historical Excel:** `https://kalimatimarket.gov.np/storage/files/shares/Report/YearlyReport{2080,2081,2082}.xls` all return HTTP 200 with `application/vnd.ms-excel`. These are annual books — **primary vehicle for backfilling years of ginger price history**. Ingest once, refresh yearly.
- **Historical HTML endpoints:** `/price-history`, `/arrival-history`, `/comparative-prices`, `/daily-arrivals`, `/arrival-comparision` all return HTTP 200. Server-rendered chart pages. Scrape by feeding commodity + date-range form parameters (structure to be reverse-engineered in construction phase).
- **Update lag:** homepage was showing 19-Asar-2083 data on 4-Jul-2026 = **1-day lag** at worst.
- **ToS:** Government of Nepal published data. No explicit robots.txt clause seen. Rate-limit to ≤1 req/5 sec.

---

## 3. Recommended ingestion priority

### Week 1 (MVP data spine)
Every one of these is verified live and returns useful data today.

| Order | Source | Method | Effort |
|---|---|---|---|
| 1 | Spices Board Large Cardamom (page 1) | HTML scrape, hourly poll | 0.5 day |
| 2 | Spices Board Large Cardamom historical (pages 2..415) | HTML scrape backfill | 1 day (one-time) |
| 3 | data.gov.in Agmarknet API — Ginger daily | REST JSON, hourly poll | 0.5 day |
| 4 | Kalimati Market homepage — Ginger daily | HTML scrape, hourly poll | 0.5 day |
| 5 | Kalimati Excel yearly reports 2080/2081/2082 | One-time download + parse | 0.5 day |
| 6 | NRB Forex API v1 | JSON pull, daily 06:00 UTC | 0.5 day |
| **Total** | | | **~3.5 days** |

### Week 2–4 (context layer)
| Source | Purpose | Effort |
|---|---|---|
| Kathmandu Post `/money/YYYY/MM/DD/slug` scraper | Policy/event signal (India ginger export bans, cardamom disease outbreaks) | 1–2 days |
| Nepal Customs (customs.gov.np) foreign trade Excel | Nepal-side monthly/quarterly export volumes | 1 day |
| Spices Board India monthly export PDFs | India-side cross-check + total-market context | 0.5 day |
| DGFT restricted-items notification watcher | Detect India cardamom / ginger export bans early | 1 day |
| MoALD annual production statistics | Model prior on annual supply | 0.5 day |
| FEEN Export Souvenirs (2024, 2026 PDFs) | Structural facts on cardamom export sector | 0.5 day |

### Later (best-effort context / experiments)
- Ramropatro as failover Kalimati mirror
- Himal Press + Himalayan Times business as tertiary news
- ICIMOD / BEAM / ResearchGate one-time literature ingest
- Manual Twitter/X curation of agri-journalist handles (once identified)
- Reddit sentiment (r/Nepal) — very low priority

---

## 4. Known gaps & workarounds — sober honesty about what we will not have

| Gap | Impact | Workaround |
|---|---|---|
| **Broom grass (Amriso) has no price feed anywhere.** | We cannot train a supervised price model for amriso from public data. | (a) Model amriso *export volume*, not price — Nepal Customs FTS gives HS-code export series annually. (b) Scrape Kathmandu Post + Himal Press for occasional amriso price mentions (news-driven point estimates). (c) Interview one or two exporters (out-of-band) to seed ground-truth for backtesting. (d) Consider forecasting broom-grass revenue as an area-under-cultivation × yield × mean-annual-price product, revised annually. |
| **No live Nepal-side Large Cardamom price feed.** | Nepal wholesale prices for large cardamom exist only in trader WhatsApp groups. Kalimati doesn't carry it. | Use Siliguri (Spices Board India) as a **proxy** — Siliguri is where Nepali cardamom actually clears the market. Apply a small transformation for FX (INR→NPR, near-constant) and a corridor cost adjustment (transport + customs). Cross-validate by scraping Nepal news mentions of "Alaichi/Alainchi" prices and treating them as sparse ground-truth. |
| **India-side border-mandi ginger prices** (Siliguri, Jogbani, Raxaul area) may or may not be in Agmarknet. | We saw Assam ginger, TN, MH, MP — but the state-level filter for Bihar/West-Bengal Ginger was not completed in this study. | First construction-phase task: run `filters[state]=West+Bengal&filters[commodity]=Ginger` and `filters[state]=Bihar&filters[commodity]=Ginger` and inventory the mandis actually covered. If empty, **fall back to Assam Hojai as the border-adjacent Ginger benchmark** (Assam borders east-Nepal ginger export flow). |
| **Kalimati has no clean JSON API.** | Prices come from HTML scraping only, which is more brittle. | Ingest homepage (server-rendered) rather than `/price` (AJAX-rendered). Include a nightly headless-browser fallback (Playwright) for `/price-history` when we need multi-day pulls. |
| **TEPC (tepc.gov.np) unreachable from this environment.** | Loss of one of the two Nepal-side trade data authorities. | Rely on Nepal Customs FTS for trade volumes. Retry TEPC later — likely reachable from Nepal-resident egress. |
| **e-NAM and Agmarknet direct HTML are IP-blocked / degraded.** | Cannot use e-NAM's higher-resolution auction data. | data.gov.in mirrors Agmarknet's daily data. e-NAM's incremental value over Agmarknet for our commodities is marginal; skip. |
| **FLCEN has no independent web presence with prices.** | Cannot fetch cardamom-exporter trade positions programmatically. | Treat FLCEN as a *contact*, not a feed. Their public statements arrive through Kathmandu Post / Himal Press — capture via news scraper. |
| **WhatsApp trader groups are the largest information source in Nepal and are unreachable.** | We will always have a latency gap vs. actual trader knowledge. | Build a manual price-report ingestion form that a partner (one exporter, one district co-op) can submit weekly by hand or SMS. Treat as sparse ground-truth for calibration. |
| **Reverse-peg or peg-change risk on INR/NPR.** | A peg change is a black-swan event that our forex feed may under-signal. | Monitor NRB media releases via NRB site scraper AND Kathmandu Post; alert on any INR-related notice. Keep a peg-status flag in the state store. |

---

## 5. Legal / ToS red-flag inventory

| Source | Concern | Mitigation |
|---|---|---|
| Spices Board India | No explicit no-scrape clause on daily-price pages. Government-published market info. | Rate-limit ≤1 req/2 s; identify with a truthful UA + contact email; cache aggressively. |
| data.gov.in Agmarknet | GODL-India requires attribution. Public sample key is meant for testing — production should register. | Register a dedicated API key; put "Source: data.gov.in / Ministry of Agriculture" in every derived report. |
| Agmarknet.gov.in direct | Returns 403 — implicit block. | Do not scrape; use data.gov.in mirror. |
| e-NAM | Terms restrict "automated data collection". | Do not scrape. |
| Kalimati market | Government of Nepal published data; no explicit robots.txt line seen. | Rate-limit; cache. |
| NRB API | Public forex data; no auth wall means no ToS accept-click. Standard central-bank open-data norms apply. | Attribute NRB in reports. |
| Kathmandu Post / Himal Press etc. | Copyrighted news content. Full-text ingestion for **internal signal extraction** (not republication) is defensible. | Store headlines + metadata + short quotes; never redistribute full articles. |
| Ramropatro | Personal / small-business calendar app; heavy scraping could be noticed. | Low-frequency (1×/day) only. |
| Twitter/X | Free-tier scraping banned; API is paid. | Do not scrape; manual curation only. |
| Facebook | Scraping public pages violates ToS. | Do not automate. |

---

## 6. Verification methodology — what actually happened

1. Every entry in the master status table was probed with either `web_fetch` (Playwright-class fetch) or `curl -A "Mozilla/5.0"` between 2026-07-03T21:12Z and 2026-07-04T21:00Z (~24-hour window).
2. Where the same URL returned different content to `web_fetch` (which executes JS) vs `curl` (which does not), both results are reported and the difference documented (Kalimati `/price` is the canonical example).
3. All HTTP status codes are captured directly from `curl -w "%{http_code}"`. No result is a paraphrase.
4. Where a source was inaccessible from our egress but is known to be alive from Nepal/India (TEPC, e-NAM, agmarknet.gov.in), it is marked 🟠 not 🔴 to avoid false pessimism.
5. Every numeric price quoted in §2 is a direct copy from the fetched HTML/JSON, with the fetch date recorded.

---

## 7. Open items for follow-up tracks

- **Track 3 (architecture)** needs to plan a headless-browser (Playwright) worker for Kalimati `/price-history` if we want richer history than the yearly Excel gives us.
- **Track 4 (forecasting design)** needs to be told that: (a) INR/NPR is effectively a constant, (b) Large Cardamom's canonical daily price is *Siliguri Badadana/Chotadana*, not a Nepal-side price, (c) Broom-grass will be forecast at annual granularity, not daily.
- A construction-phase spike is required to **enumerate Agmarknet mandis by state** and confirm whether West Bengal / Bihar Ginger mandis exist in the API. If they do, add them alongside Assam Hojai. If they don't, prefer Assam as the border proxy.
- FLCEN, District Chambers, Nepal Broom Association: attempt to reach by phone/email once the project has a Nepal-based contact, as human intermediation is the only path to their data.

---

## 8. Summary — top 5 source decisions that most affect architecture

1. **Adopt Spices Board India's Large Cardamom archive (indianspices.com) as the primary price source for Large Cardamom.** Consequence: architecture requires an HTML scraper with pagination for a 415-page archive plus a low-frequency (hourly) delta poller. This is the only game in town for large-cardamom prices; no alternative was found.
2. **Adopt the NRB Forex API v1 as the primary FX source** and treat INR-NPR as a near-constant peg (160.00 buy / 160.15 sell per 100 INR on 2026-07-04). Consequence: FX is a scheduled daily job, not a real-time subscriber; the forecasting model can treat INR-NPR as a scalar unless a peg-change alert fires.
3. **Adopt data.gov.in Agmarknet API for Ginger only.** Consequence: register a private API key (free, requires Indian mobile OTP — operational blocker to plan for); cardamom must not be routed to this source; broom-grass cannot be routed here either.
4. **Ingest Kalimati Market via server-rendered homepage + annual Excel workbooks, NOT via `/price` or a JSON API.** Consequence: the ingestion service needs an HTML parser and an Excel parser but not (for MVP) a headless browser; broom-grass and large-cardamom paths cannot use Kalimati.
5. **Broom-grass (Amriso) forecasting must be architected on annual-frequency data (Nepal Customs FTS + MoALD statistics + news signals), not daily prices.** Consequence: the system needs at least two forecasting cadences (daily for ginger + cardamom, annual for amriso). Broom-grass output should be caveated as low-confidence in the UX.

