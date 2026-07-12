# Nepal Cash-Crop Market Analysis — Track 1

**Scope:** Deep due-diligence market & commodity research for a Nepal cash-crop price-forecasting agent system.
**Commodities covered:** Large Cardamom (Alaichi / *Amomum subulatum*), Ginger (Aduwa / *Zingiber officinale*), Broom Grass (Amriso / Kucho / *Thysanolaena maxima* a.k.a. *T. latifolia*).
**Research cut-off date:** 3 July 2026.
**Author role:** Commodity market analyst — outputs feed requirements, architecture and forecasting design.

---

## Executive Summary

1. **All three commodities are structurally single-buyer exposures to India.** Cardamom exports run at ~99% to India, ginger at >98%, and broom grass at effectively 100% since Bangladesh stopped absorbing volume around FY 2022/23. Any credible price-forecasting system must treat "India buying behaviour" as the dominant exogenous signal, not a diffuse global market.
2. **Cardamom is in a high-priced, high-volatility regime.** Nepal set a record earnings year in FY 2025/26 (Rs 12.01 billion on 6,034 tonnes in the first 11 months), with Bold-grade trading around Rs 2,600/kg [Kathmandu Post 23 Jun 2026](https://kathmandupost.com/money/2026/06/23/nepal-earns-record-rs12-billion-from-large-cardamom-exports). Historic swing: Rs 3,000/kg peak (2016) → Rs 700/kg trough (mid-July 2022) — a ~4× peak-to-trough range within eight years.
3. **Ginger's price history is one of the most violent in South Asian agriculture.** Verified boom-bust: Rs 170/kg (FY 2012/13) → Rs 10–15/kg (FY 2016/17) after India's January-2016 border-block → recovery to Rs 240–250/kg wholesale (mid-2023) on Indian shortage → collapse again in FY 2024/25 (Mechi customs exports −59.7% YoY). A forecasting model that does not model India-side quarantine actions and Indian domestic production as first-order inputs will be worthless.
4. **Broom grass is a young export boom with weak instrumentation.** Nepal went from Rs 52 million (FY 2017/18) to Rs 1.32 billion (FY 2023/24) of exports — a 25× jump in six years — but with **no formal grading system, no futures market, and no daily reference price**. The forecasting task here is nearer to "detect regime change" than "forecast a mean-reverting series."
5. **Nepal-side and India-side grade names are different — do not conflate them.** Verified Nepal-trader grades for large cardamom (from FLCEN President, Dec 2025): **Bold, Jumbo Jet, Ordinary**. Verified India-side Spices Board wholesale grades: **Badadana, Chotadana** (at Singtam, Gangtok, Siliguri auctions). "AGEB / Extra Bold / 8mm / 7mm" are Small Green Cardamom grades from Kerala and **do not apply to Nepali large cardamom** — the original spec appears to conflate two different species.
6. **Price-discovery is physical, oral and lagged.** For all three commodities the *actual* price is set in a handful of physical mandis (Birtamod, Dharan, Gaighat on Nepal side; Siliguri, Singtam, Gangtok on India side) via face-to-face negotiation between Nepali sellers and Indian buyers. The Spices Board of India publishes some of these numbers daily, but Nepal has no public daily quote for any of these three commodities. This is the largest data-availability constraint the forecasting system must design around.
7. **Cross-border regulatory shocks dominate — not weather.** Every documented ginger crash and at least one cardamom disruption traces to India-side action (customs blocks, phytosanitary claims, quarantine at Panitanki / Kakarvitta / Nepalgunj). Weather explains yield; policy explains price. The system should treat DGFT circulars, Indian plant-quarantine notices, and Kakarvitta-Panitanki traffic disruption headlines as leading indicators.

---

## 1. Large Cardamom (Alaichi, *Amomum subulatum*)

### 1.1 Production Geography

**Nepal — primary districts.** Concentrated in the eastern hills. Government and FAO data attribute the bulk of production to Ilam, Panchthar, Taplejung, Sankhuwasabha, and secondary volumes in Terhathum, Bhojpur, Dhankuta [Kathmandu Post 23 Jun 2026](https://kathmandupost.com/money/2026/06/23/nepal-earns-record-rs12-billion-from-large-cardamom-exports) [Kathmandu Post 27 Dec 2025](https://kathmandupost.com/money/2025/12/27/calls-mount-to-diversity-nepal-s-cardamom-export-market-as-shipments-soar). Taplejung is the single largest district (~4,500 ha, >2,500 tonnes/year). Cultivation has now spread to 46 districts including Dadeldhura, Lamjung, and parts of Bagmati and Gandaki provinces (Ibid.).

**Nepal — scale.** 16,382 ha under cultivation per the June 2026 Kathmandu Post article citing government data (Ibid.); FLCEN puts it at "around 18,000 ha including over a quarter new acreage" per Dec 2025 [Kathmandu Post 27 Dec 2025](https://kathmandupost.com/money/2025/12/27/calls-mount-to-diversity-nepal-s-cardamom-export-market-as-shipments-soar). FAO's One Country One Priority Product page reports 16,565 ha, 9,545 tonnes production, 0.58 t/ha productivity [FAO OCOP Nepal](https://www.fao.org/one-country-one-priority-product/asia-pacific/nepal/en). ~60,000–65,000 families are directly involved in production.

**Rest of the world.** Nepal is the single largest producer. Two conflicting share figures across sources:
- Kathmandu Post (23 Jun 2026): Nepal 52%, India 37%, Bhutan 11% of global production.
- Kathmandu Post (27 Dec 2025): Nepal 68%, followed by India and Bhutan.
- FAO/ESCAP Market Intelligence Series (2023, cited via Kathmandu Post) ranks Nepal 5th in global *cardamom* production and 4th in exports — this figure lumps large + small cardamom.

The 52% figure is more consistent with academic sources ([Springer 2020](https://link.springer.com/article/10.1007/s43546-020-00014-9), [BiomedCentral 2024](https://agricultureandfoodsecurity.biomedcentral.com/articles/10.1186/s40066-023-00456-y)) and is likely the more reliable large-cardamom-specific number. Growing regions outside Nepal: Sikkim and Darjeeling (India); Bhutan. Large cardamom was introduced to Ilam from Sikkim in 1865.

**Approximate annual tonnage.** Nepal ~ 9,500–10,000 tonnes/year (FAO OCOP; also consistent with 2019 academic figure of 9,545 t from 18,748 ha — [ResearchGate](https://www.researchgate.net/figure/price-trend-of-large-cardamom-at-Birtamod-market_fig4_339311342)). Global production estimates range 18,000–25,000 tonnes depending on methodology.

### 1.2 Trade Flow & Price Discovery

**Export ratio.** ~90% of production exported historically ([ResearchGate 2020](https://www.researchgate.net/publication/345901546_LARGE_CARDAMOM_PRODUCTION_AND_MARKETING_IN_NEPAL_A_REVIEW)); TEPC 2013–17 data cited in academic reviews put India's share of Nepali cardamom exports at ~99%. The 2026 KP article confirms "India remains the dominant buyer, absorbing around 99 percent of Nepal's exports." Nepal is a net exporter of the spice.

**Onward re-export chain (critical mechanic).** Indian traders take Nepal's cardamom to Delhi/Amritsar and re-export to Pakistan and the Gulf. Pakistan alone takes ~60% of India's cardamom exports [Kathmandu Post 23 Jun 2026](https://kathmandupost.com/money/2026/06/23/nepal-earns-record-rs12-billion-from-large-cardamom-exports). This means Nepal-side price is a function of Pakistani biryani/festive demand filtered through Indian intermediary margins.

**Border checkpoints.** Kakarvitta (Mechi customs, eastern border facing Panitanki/Siliguri, West Bengal) is the dominant route for eastern-hill cardamom. Confirmed volume: Q1 FY 2080-81 (2023/24) alone saw 1,510 MT of "black cardamom" worth Rs 1.21 billion cross at Kakarvitta [Nepal Desk 29 Nov 2023](https://nepaldesk.com/news/koshi-provinces-cash-crop-boom-2080-81). Panitanki-Kakarvitta closures in 2020 halted cardamom trucks alongside broom grass [Kathmandu Post 22 Jun 2020](https://kathmandupost.com/money/2020/06/22/india-continues-to-halt-the-movement-of-nepali-cargo-trucks-at-panitanki-border-point). Bhairahawa/Birgunj carry marginal cardamom volume — the crop is grown east.

**Physical price-discovery hubs.**
- **Nepal side:** Birtamod (Jhapa) is the principal trading hub (repeated in every Kathmandu Post article since 2018). Dharan and Gaighat are secondary — they serve ginger more than cardamom.
- **India side:** Siliguri (West Bengal), Singtam (Sikkim), Gangtok (Sikkim) are the daily-price benchmark markets published by Spices Board of India [Spices Board India](http://indianspices.com/). Recent example prices: Singtam Badadana Rs 1,400/kg on 25-Jun-2026; Siliguri Badadana Rs 1,675/kg on 11-Jun-2026; Gangtok Chotadana Rs 1,300–1,350/kg on 11-Jun-2026.

**Formal vs informal split.** No hard published number for the informal share of cardamom specifically. TEPC and DoC customs data only capture formal flow through checkpoints. Because cardamom is high-value/low-volume and dominantly declared (unlike ginger), the formal share is believed to be significantly higher than for the other two commodities — but this is inference, not a cited figure.

**Notable price-discovery quirk.** The Nepal-side wholesale price in Rs/kg is typically *higher* than the India-side quoted price at Singtam/Siliguri, because Nepal-side quotes are for cured, tail-cut, graded product ready for onward wholesaling, whereas Indian mandi quotes may reflect intermediate transactions. This must be accounted for in any joint model.

### 1.3 Grading & Quality Dimensions

**Nepal-trader grading (verified from FLCEN President Dipak Nepal, Dec 2025):**

| Grade | Dec 2025 price (Rs/kg) |
|-------|-----------------------|
| **Bold** | 2,600 |
| **Jumbo Jet** | 2,425 |
| **Ordinary** | 2,350 |

Source: [Kathmandu Post 27 Dec 2025](https://kathmandupost.com/money/2025/12/27/calls-mount-to-diversity-nepal-s-cardamom-export-market-as-shipments-soar). The earlier Dec-2023 KP article reported the same three-tier structure with "normal quality at Rs1,800 per kg" — [Kathmandu Post 13 Dec 2023](https://kathmandupost.com/money/2023/12/13/soaring-demand-and-falling-yields-propel-large-cardamom-price-to-double).

**India-side wholesale grading (verified from Spices Board daily reports):**

| Grade | Meaning | Reference market |
|-------|---------|------------------|
| **Badadana** | "big grain" — larger, better-shaped capsules | Singtam, Siliguri, Gangtok |
| **Chotadana** | "small grain" — smaller capsules | Singtam, Siliguri, Gangtok |

Source: [Spices Board India daily price feed](http://indianspices.com/).

**Cultivar-based quality.** Post-harvest processing academic literature identifies major cultivars Ramsey, Sawney, Golsey, Varlangey; each has different capsule size and oil profile ([ResearchGate 2018](https://www.researchgate.net/publication/321588570_Post-harvest_and_value_chain_management_of_large_cardamom_in_hills_and_uplands)). Curing is done in *bhattis* (traditional smoke-fired ovens) at 45–55 °C to bring moisture to ~10–12%. This is *the* distinctive Nepali quality signal — smoky aroma prized in biryani.

**ISO standard.** ISO 10622:1997 specifies large cardamom capsule quality — empty/malformed capsules ≤5% by number, immature/wrinkled ≤7% by mass — [ISO 10622:1997 spec](https://standards.iteh.ai/catalog/standards/iso/38168139-3de3-4f85-889d-8162e1fbc09b/iso-10622-1997). This is a formal export standard but is not routinely referenced in Nepal-India border trade.

**Correction to the user's spec:**
- "**Jumbo Jet / SD / Ordinary**" — verified as "Bold / Jumbo Jet / Ordinary" in Nepal trade practice. "SD" is not confirmed in any primary source I could find; it may be a Nepal-trader shorthand for "Seed-Damaged" or a regional variant, but this could NOT be verified.
- "**Super-bold / AGEB**" — these are **Small Green Cardamom (Kerala, Kochi auctions)** grades, NOT applicable to Nepali large cardamom. AGEB stands for "Alleppey Green Extra Bold" and is a small-cardamom size-and-colour classification (typically 7 mm / 8 mm / Extra Bold) ([PureLeven cardamom grade guide](https://pureleven.com/blogs/cooking-spices/kerala-cardamom-grade-guide-8mm-vs-7mm)). Any forecasting system that treats "AGEB Nepali large cardamom" as a valid grade will produce wrong features. Flag: **do not conflate species**.

### 1.4 Seasonality & Harvest Calendar

**Harvest window.** Two slightly different windows are quoted:
- Kathmandu Post 21 May 2023 (Nirmal Bhattarai, then FLCEN president): "harvested between mid-July and mid-October."
- Kathmandu Post 20 Jun 2023: "Normally, large cardamom is harvested from September to December."
- Kathmandu Post 27 Dec 2025: "October–November is the peak harvest season."

Reconciled reading: harvest opens in late July/August in lower-altitude plots and peaks in October–November across the main producing districts. December–January is when cured product enters the Birtamod trading system in bulk.

**Price seasonality.** New-crop pressure (Nov–Jan) historically pushes farmgate prices *down*, but 2024 and 2025 both saw prices *rise* into the harvest because of Ramadan-driven forward buying by Indian re-exporters — [Kathmandu Post 31 Dec 2024 "Large cardamom prices soar amid Ramadan demand"](https://kathmandupost.com/money/2024/12/31/large-cardamom-prices-soar-amid-ramadan-demand). Buyers in Q4 2025/Q1 2026 were already forward-buying for Ramadan Feb–Mar 2027 [Kathmandu Post 23 Jun 2026](https://kathmandupost.com/money/2026/06/23/nepal-earns-record-rs12-billion-from-large-cardamom-exports). **The Islamic lunar calendar shift of Ramadan is therefore a first-order seasonal input.**

**Festival cycles that materially move price.** Ramadan/Eid (Pakistan and Gulf biryani demand). Dashain/Tihar have marginal Nepal-side domestic effect only — domestic consumption is small. Indian wedding season (Nov–Feb) contributes some support to Chotadana/Ordinary grades used in masala blends.

### 1.5 Historical Price Shocks (last ~12 years)

| Year | Price event (Nepal-side wholesale) | Trigger | Source |
|------|-----------------------------------|---------|--------|
| 2014 | Rs 2,700/kg (record at the time) | Sikkim/Bhutan production dip, viral disease | [KP 31 Dec 2024](https://kathmandupost.com/money/2024/12/31/large-cardamom-prices-soar-amid-ramadan-demand) |
| 2016 | **Rs 3,000/kg all-time high** | Continued production dip in Sikkim | Ibid. |
| 2018 | Rs 850/kg (−68% from peak) | Nepal supply recovery + Sikkim plantings maturing | Ibid. |
| mid-July 2022 | **Rs 700/kg trough** | Post-COVID logistics normalisation + Nepal bumper crop | [KP 23 Jun 2026](https://kathmandupost.com/money/2026/06/23/nepal-earns-record-rs12-billion-from-large-cardamom-exports) |
| Dec 2020 (season start) | Rs 750–875/kg | Rebound from 2019 lows on tighter global supply | [KP 4 Dec 2020](https://kathmandupost.com/29/2020/12/04/nepali-cardamom-growers-and-traders-cheer-rebound-in-prices) |
| May 2023 (harvest year FY 2022/23) | Rs 700–1,000/kg range, ~Rs 850 average | Production up 50% YoY, exports +65% to 7,871 t in 9 months | [KP 21 May 2023](https://kathmandupost.com/money/2023/05/21/large-cardamom-exports-hit-record-rs6-36-billion-in-9-months) |
| June 2023 (forecast for 2023 crop) | Expected 40% output drop | Drought + pest infection | [KP 20 Jun 2023](https://kathmandupost.com/money/2023/06/20/large-cardamom-likely-to-see-sharp-fall-in-output) |
| Nov 2024 | "Near-record" surge | Global demand + tightening supply | [KP 12 Nov 2024](https://kathmandupost.com/money/2024/11/12/large-cardamom-prices-hit-near-record-levels) |
| Dec 2024 | Rs 1,250 → higher on Ramadan demand | Ramadan-forward Indian buying | [KP 31 Dec 2024](https://kathmandupost.com/money/2024/12/31/large-cardamom-prices-soar-amid-ramadan-demand) |
| Dec 2025 | Bold Rs 2,600 / Jumbo Jet Rs 2,425 / Ordinary Rs 2,350 (last year had touched Rs 2,800) | Sustained Gulf/Pakistan demand | [KP 27 Dec 2025](https://kathmandupost.com/money/2025/12/27/calls-mount-to-diversity-nepal-s-cardamom-export-market-as-shipments-soar) |
| **FY 2025/26 (11 months, mid-July 2025 – mid-June 2026)** | **Record Rs 12.01 billion / 6,034 tonnes / ~Rs 2,500/kg average** | Tight global supply, stable demand | [KP 23 Jun 2026](https://kathmandupost.com/money/2026/06/23/nepal-earns-record-rs12-billion-from-large-cardamom-exports) |

**"2025 export surge story" (user's spec) — verified.** The story exists and is real. It is the FY 2025/26 record (Rs 12.01 billion on 6,034 tonnes), driven by *value*, not volume — volumes were below some prior years. The 60% YoY jump in first-5-months exports was reported in Dec 2025 (Rs 5.53 billion vs prior-year same period).

### 1.6 Regulatory & Policy

**India-side.** Large cardamom does not face India's ginger-style quarantine harassment. It is on India's SAFTA and Nepal-India Trade Treaty positive list. Duty-free entry for Nepali cardamom into India is the current norm. India's Spices Board runs auctions; Nepal-origin cardamom feeds Delhi Khari Baoli spice wholesale market and Amritsar for onward Pakistan re-export.

**Nepal-side.** Listed in NTIS (Nepal Trade Integration Strategy) as a priority export. No export duty. GI (Geographical Indication) certification is being pursued (FAO recommendation reiterated in Jun 2026 KP article). Nepal government provides subsidised saplings and pest-management programmes but no minimum support price.

**Bangladesh access.** Blocked by 89% cumulative tariff (5–7 duties stacked) despite SAFTA 5% preference. Direct 44-km Kakarbhitta-Panitanki-Phulbari-Banglabandha route would give Nepal 4-day transit but is not being used at scale. TEPC recommends government negotiate this — [Kathmandu Post 27 Dec 2025](https://kathmandupost.com/money/2025/12/27/calls-mount-to-diversity-nepal-s-cardamom-export-market-as-shipments-soar).

**Pakistan access.** Blocked by lack of direct India transit for Nepali goods. Nepal cannot ship directly. TEPC has floated a Kerung (Gyirong)-China-Karachi land route (4,876 km, ~19-day transit) as a hypothetical alternative — not currently operational — [Kathmandu Post 23 Jun 2026](https://kathmandupost.com/money/2026/06/23/nepal-earns-record-rs12-billion-from-large-cardamom-exports).

### 1.7 Current Market State (as of Jul 2026)

- **Latest verified Nepal-side prices (Dec 2025 quote from FLCEN, likely representative into H1 2026):** Bold Rs 2,600 / Jumbo Jet Rs 2,425 / Ordinary Rs 2,350 per kg.
- **Latest India-side auction prices (Spices Board, Jun 2026):** Singtam Badadana Rs 1,400/kg (25 Jun 2026); Gangtok Badadana Rs 1,450/kg / Chotadana Rs 1,300–1,350/kg (11 Jun 2026); Siliguri Badadana Rs 1,675/kg (11 Jun 2026).
- **FY 2025/26 record earnings** confirmed: Rs 12.01 billion / 6,034 tonnes (first 11 months).
- **Traders forward-buying for Ramadan Feb–Mar 2027.**
- **No active border ban or dispute on cardamom** as of Jul 2026.

### 1.8 Key Players & Associations

- **Federation of Large Cardamom Entrepreneurs, Nepal (FLCEN)** — the dominant industry body. President as of 2026: Dipak Nepal (also referred to as "Deepak Nepal" in Dec 2025 KP article). Previous presidents: Nirmal Bhattarai (through 2023–24). FLCEN also known as "Large Cardamom Entrepreneurs Association of Nepal" in older articles — same body, name variation.
- **Everest Large Cardamom Industries** (Arjundhara, Jhapa) — Nirmal Bhattarai's firm — one of the notable processing exporters.
- **Trade and Export Promotion Centre (TEPC)** — Government of Nepal statistical and policy body.
- **Department of Customs** — publishes commodity-wise export data by checkpoint.
- **Kakarvitta Plant Quarantine Office** — required checkpoint for phytosanitary certification.
- **Indian buyer concentration.** Buyers are concentrated in Siliguri, Delhi (Khari Baoli), and Amritsar. Traders operate on thin margins by re-exporting to Pakistan/Gulf. No single dominant firm on the buy side is publicly named — buyer concentration is regional, not corporate.

### 1.9 Price Drivers Ranked (evidence-weighted)

1. **India demand pull (via re-export to Pakistan/Gulf).** Every major up-move in Nepali cardamom price is traceable to Indian intermediaries forward-buying for Ramadan/Eid or Gulf festival demand. Evidence: 2024, 2025, 2026 all show Ramadan-driven Q4-of-fiscal-year price surges.
2. **Cross-regional supply shocks (Sikkim/Bhutan production).** 2014–2016 all-time high traces to Sikkim viral disease. Any weather or pest event in the eastern Himalayan producing arc moves price globally because Nepal+India+Bhutan = ~100% of world supply.
3. **Nepal-side yield disease / drought.** June 2023 drought and pest event was flagged as risking a 40% output drop; this was a leading indicator for the 2024 price surge. Cardamom is planted once and cropped for ~15–20 years, so yields are highly sensitive to disease pressure.
4. **Currency (INR/NPR peg + Pakistani rupee / Gulf FX).** NPR is pegged to INR at 1.6:1. Pakistan's rupee weakness makes cardamom expensive in PKR terms and can compress demand.
5. **Panitanki–Kakarvitta border friction.** Not the primary shock driver for cardamom (unlike ginger), but 2020 saw truck delays that affected shipments.
6. **Nepal-side hoarding behaviour.** FLCEN's Jun 2026 comment: unusually stable prices this year discouraged farmer hoarding, and product moved cleanly into the trading system. Hoarding vs. release is a real short-term price driver.
7. **India-side re-export policy (DGFT).** Historically stable for cardamom, but any change to India's cardamom re-export rules to Pakistan (e.g., during India-Pakistan diplomatic tensions) would show up directly in Nepal-side prices.

---

## 2. Ginger (Aduwa, *Zingiber officinale*)

### 2.1 Production Geography

**Nepal — primary districts.** Ginger is more geographically dispersed than cardamom. Two main clusters:
- **Eastern hills (Mechi & Koshi corridors):** Ilam, Panchthar, Taplejung, Dhankuta, Terhathum, Sankhuwasabha, Khotang, Udayapur — feed Birtamod/Dharan/Gaighat markets [Kathmandu Post 3 Jul 2023](https://kathmandupost.com/money/2023/07/03/ginger-prices-soar-on-low-output-in-india).
- **Western/mid-western hills:** Salyan, Palpa, Nawalparasi, Dang, Pyuthan, Rolpa, Surkhet — feed Butwal, Tansen, Nepalgunj-side exports [Kathmandu Post 9 Jan 2016](https://kathmandupost.com/money/2016/01/09/india-bars-entry-of-ginger-from-nepal).

Palpa is a historically famous "ginger district": before 2015 it had ~1,300 ha under ginger; by 2022 acreage had shrunk 90% and production plunged 95% after the 2016 crash — [Kathmandu Post 15 Feb 2022](https://kathmandupost.com/money/2022/02/15/ginger-farmers-face-hard-times-after-market-crashes).

**Rest of the world.** Nepal is the **third-largest producer globally**, after China and India ([Nepali Times 8 Sep 2016](https://nepalitimes.com/ginger-politics); confirmed by FAO cited via AGRIS: Nepal contributes ~9.2% of global production, growth rate ~6.67%/yr). India is both a large producer (Karnataka, Kerala, North-East) and Nepal's dominant buyer.

**Approximate annual tonnage.** Nepal ~285,000–320,000 tonnes/year at peak (production is volatile). Cultivated area estimates from Palpa alone: 1,260 ha for the district — [Kathmandu Post 23 Mar 2025](https://kathmandupost.com/money/2025/03/23/women-s-cooperative-in-palpa-exports-8-tonnes-of-unprocessed-ginger-to-europe). Global ginger trade ≈ USD 1.48 billion in 2024 ([Tendata 2024](https://www.tendata.com/blogs/export/10399.html)); Nepal captures a small % of value despite large volume because it exports mostly fresh, unwashed, ungraded.

### 2.2 Trade Flow & Price Discovery

**Export ratio.** >98% of Nepal ginger exported goes to India ([Kathmandu Post 15 Feb 2022](https://kathmandupost.com/money/2022/02/15/ginger-farmers-face-hard-times-after-market-crashes)). Small volumes going to Europe are new (2024–25 pilot shipments from Palpa women's cooperative, e.g. 8.69 tonnes fresh + 12 tonnes dried planned) — [Kathmandu Post 28 Jun 2025](https://kathmandupost.com/money/2025/06/28/how-a-nepali-village-is-going-global-with-ginger-beans).

**Recent export volume/value trajectory:**

| Fiscal Year | Volume | Value | Source |
|-------------|--------|-------|--------|
| FY 2014/15 | 24,548 t | Rs 464.9 million | [KP 9 Jan 2016](https://kathmandupost.com/money/2016/01/09/india-bars-entry-of-ginger-from-nepal) |
| FY 2015/16 (5 mo) | 12,133 t | Rs 198.4 million | Ibid. |
| FY 2021/22 | 11,958 t | Rs 641.45 million | [KP 3 Jul 2023](https://kathmandupost.com/money/2023/07/03/ginger-prices-soar-on-low-output-in-india) |
| FY 2022/23 (11 mo) | 21,098 t | Rs 997.76 million | Ibid. |
| FY 2023/24 (10 mo) | Ginger exports +39.9% YoY to Rs 1.03 billion | — | [KP 29 Mar 2024](https://kathmandupost.com/money/2024/03/29/exports-of-high-value-nepali-products-rise-5-percent) |
| FY 2024/25 (Mechi customs, 11 mo) | −59.7% YoY | — | [Rising Nepal Daily](https://risingnepaldaily.com/news/64004) |

**Border checkpoints.** For a system that must model ginger, this is *the* most important geographic data point:
- **Kakarvitta (Mechi)** — dominant for eastern-hill ginger. Q1 FY 2080-81 (2023/24): 1,793 MT worth Rs 230 million crossed here [Nepal Desk 29 Nov 2023](https://nepaldesk.com/news/koshi-provinces-cash-crop-boom-2080-81).
- **Nepalgunj** — dominant for mid-western ginger (Dang/Salyan/Rolpa/Pyuthan). ~10,000+ tonnes/year annually per 2016 Nepalgunj Customs data.
- **Bhairahawa** — carries some volume; stayed open during the 2016 Kakarvitta/Nepalgunj block.
- **Birgunj** — minor for ginger; more relevant to bulk industrial trade.
- **Jogbani (adjacent to Biratnagar)** — small volumes.

**Physical price-discovery hubs:**
- **Nepal side:** Birtamod (Jhapa) for Mechi corridor (Ilam/Panchthar/Jhapa); Dharan for Dhankuta/Tehrathum/Sankhuwasabha; Gaighat (Udayapur) for Udayapur/Khotang. Butwal/Tansen for Palpa. Nepalgunj for mid-western districts.
- **India side:** Naxalbari (across Mechi border in West Bengal) is the primary *processing centre* — Nepali ginger is cleaned, sorted by size, then dispatched. Onward markets: Kolkata, Patna, Delhi. Bihar mandis in Jogbani/Forbesganj area also receive volumes. Siliguri handles some cross-trade.

**Formal vs informal split.** Not directly quantified in a citable source, but heavily informal. The 2020 KP article on middlemen documents farmgate Rs 40 → cross-border Rs 160 (3–4× markup), most captured by unrecorded intermediary trade — [Kathmandu Post 27 Aug 2020](https://kathmandupost.com/money/2020/08/27/farmers-get-raw-deal-as-middlemen-take-lion-s-share). Traders openly transport ginger to Naxalbari without full formal declaration when it suits them.

### 2.3 Grading & Quality Dimensions

**Nepali market practice:** Ginger is traded overwhelmingly as **fresh rhizome ("kacho aduwa")** with minimal grading. Mercy Corps estimates ~75% of Nepal ginger is traded fresh, essentially unprocessed [Mercy Corps Nepal Ginger Farming](https://www.mercycorps.org/nepal-ginger-farming). Some regional distinction: eastern-region ginger has higher oil/oleoresin content, valued by Indian Ayurveda buyers.

**Dried ginger ("sutho" / "sunth" / dry ginger).** Processed in Palpa cooperative operations for European export (2024/25 pilots). Sutho typically means peeled, sun-dried or oven-dried ginger at <12% moisture (verified from export listings, e.g. [Accio Nepal ginger EU spec](https://www.accio.com/plp/ginger-supplier-nepal-for-eu)). Sutho is a separate commodity from fresh ginger in trade practice — different price, different buyers, but Nepal exports it in small volumes (dozens to low hundreds of tonnes/year).

**No formal grade system in domestic trade.** Sizing (large/medium/small rhizomes) is done at Naxalbari processing centres, not before border crossing. Contrast with cardamom's Bold/Jumbo Jet/Ordinary system: ginger has no equivalent Nepal-side taxonomy in day-to-day trade. This means "price of ginger" is a single blended number per market per day.

**Codex/international.** Codex Alimentarius has a draft standard for ginger (rhizomes for fresh consumer supply) [FAO Codex Draft Ginger](https://www.fao.org/3/w7169e/w7169e0m.htm). Not applied in Nepal-India trade.

### 2.4 Seasonality & Harvest Calendar

**Harvest.** Planting is February–March; harvest is **December through March**, with peak marketing December–February. Ginger stores poorly as fresh (rots in weeks), which drives the boom-bust pattern: if buyers do not appear at harvest, the crop rots in fields (2020 and 2022 both saw farmers refuse to harvest due to no buyer).

**Festival cycles.**
- Dashain-Tihar (Oct–Nov): modest domestic consumption bump, largely absorbed by fresh-market demand.
- No major religious festival demand for ginger comparable to cardamom-Ramadan.
- Indian winter demand for tea-with-ginger, Ayurvedic products (Chyawanprash season Sep–Nov) creates seasonal Indian pull ahead of Nepal's harvest peak.

**Price seasonality.** Historically prices trough at harvest (Jan–Feb) and rise into off-season (May–Aug). But this is dominated by India-supply-shock cycles rather than pure calendar effects.

### 2.5 Historical Price Shocks

| Year | Event | Magnitude | Trigger | Sources |
|------|-------|-----------|---------|---------|
| FY 2012/13 | Peak Rs 170/kg | Rs 170/kg wholesale | Indian ginger crop failure | [KP 3 Jul 2023](https://kathmandupost.com/money/2023/07/03/ginger-prices-soar-on-low-output-in-india) |
| **Jan 2016** | **India bars entry** | Shipments stopped at Nepalgunj despite valid paperwork; 26 t returned | India-side unstated policy shift; suspected pesticide/quarantine pretext | [KP 9 Jan 2016](https://kathmandupost.com/money/2016/01/09/india-bars-entry-of-ginger-from-nepal) |
| Jun 2017 | Prices collapse | Rs 5–10/kg; Rs 200/kg fall in some cases | Continued export friction | [KP 19 Jun 2017](https://kathmandupost.com/money/2017/06/19/ginger-farmers-in-peril-fail-to-diversify-exports) |
| Jul 2017 | India halts trucks 2 weeks | Then resumed | Unilateral India action | [KP 22 Jul 2017](https://kathmandupost.com/money/2017/07/22/ginger-exports-to-india-back-on-track-for-now) |
| **FY 2016/17** | **Rs 10–15/kg (verified trough)** | Vs Rs 170 in FY 2012/13 → 90%+ collapse from peak | Combined India border-block + oversupply | [KP 3 Jul 2023](https://kathmandupost.com/money/2023/07/03/ginger-prices-soar-on-low-output-in-india) |
| Feb 2018 | India lifts ban | Price Rs 25/kg (down from Rs 190 three years earlier) | Diplomatic resolution | [KP 7 Feb 2018](https://kathmandupost.com/money/2018/02/07/ginger-farmers-breathe-sigh-of-relief-after-india-lifts-ban) |
| Jul 2020 | **COVID border-restriction crash** | Prices down >60% | India border effectively closed; Panitanki truck halts | [KP 7 Jul 2020](https://kathmandupost.com/money/2020/07/07/nepali-ginger-farmers-face-plunging-prices-as-virus-hits-export-trade); [KP 22 Jun 2020](https://kathmandupost.com/money/2020/06/22/india-continues-to-halt-the-movement-of-nepali-cargo-trucks-at-panitanki-border-point) |
| Feb 2022 | Palpa production plunge | 95% drop in Palpa output vs peak; farmgate Rs 50–60/kg | Multi-year price uncertainty → farmers exited | [KP 15 Feb 2022](https://kathmandupost.com/money/2022/02/15/ginger-farmers-face-hard-times-after-market-crashes) |
| Jul 2023 | **Rs 240–250/kg wholesale record** | Rs 40 → Rs 250 6× rise | Indian ginger production −60% YoY (Kerala/Karnataka disease) | [KP 3 Jul 2023](https://kathmandupost.com/money/2023/07/03/ginger-prices-soar-on-low-output-in-india) |
| Jan 2025 | Rs 120 → Rs 25/kg in a year | Cross-border ginger price collapse | Recovery of Indian production | [Times of India 20 Jan 2025](https://timesofindia.indiatimes.com/city/kozhikode/rs-120-to-rs-25/kg-in-a-year-cross-border-ginger-farmers-in-crisis/articleshow/117407387.cms) |
| **FY 2024/25** | Mechi customs ginger exports **−59.7% YoY** | Sharp export decline | Indian domestic price collapse → no arbitrage | [Rising Nepal Daily](https://risingnepaldaily.com/news/64004) |

**Verifications of user's spec:**
- "2016-17 collapse Rs 170 → Rs 10-15/kg" — **VERIFIED** to the letter. Peak Rs 170 was FY 2012/13; trough Rs 10–15 was FY 2016/17. The 4-year gap between peak and trough is important: it's not a 12-month move, it's a multi-year decline that bottomed in 2016-17 after the January 2016 India ban made things worse.
- "2020-21 India border-restriction crash" — **VERIFIED.** COVID-triggered Panitanki closures and Indian customs delays crashed prices; multiple KP articles from Jun-Jul 2020 confirm.

### 2.6 Regulatory & Policy Levers

**India's use of phytosanitary regime against Nepali ginger — verified pattern:**
- **January 2016 block.** No formal DGFT notification cited; traders reported "Indian officials have not told us why." Suspected pretexts: alleged pesticide residue, alleged quarantine pest presence. Bhairahawa checkpoint stayed open, suggesting *selective* rather than blanket enforcement.
- **July 2017 two-week halt.** Similar informal blockage. Resolved diplomatically.
- **February 2018 lift.** Formal resumption.
- **June 2020 Panitanki truck halts.** Broader COVID-era border friction, hitting cardamom and broom grass simultaneously.
- **General pattern:** India uses quarantine/phytosanitary discretion, not published bans. The DGFT restricted-item list has *not* formally moved ginger to Prohibited/Restricted for Nepal origin (Nepal-India Trade Treaty gives Nepal preferential access), but India-side field officers exercise wide discretion at physical checkpoints.

**Nepal-side policy.**
- Ginger is on the NTIS priority list. No export duty.
- Nepal briefly (June 2019) tried to require pesticide-residue testing on *imports* from India, then rolled it back under Indian pressure — [KP 7 Jul 2019](https://kathmandupost.com/national/2019/07/07/all-you-need-to-know-about-the-debate-over-pesticide-residue-tests). This episode is instructive: it shows Nepal has weak testing infrastructure and cannot easily impose reciprocal SPS.
- **World Bank Feb 2025** reports Nepal has recently built pest-treatment capacity to meet high-value-market SPS standards, opening potential for direct EU/China exports [World Bank Blog 11 Feb 2025](https://blogs.worldbank.org/en/trade/nepal-exports-of-fruits-and-spices-may-rise-with-new-domestic-in).
- Government provides subsidised seeds through the Prime Minister Agriculture Modernization Project; Rs 8 million/year in Palpa alone for ginger/turmeric zones.

**DGFT restricted-item list.** No confirmed change specifically restricting ginger from Nepal in the past 5 years. India regulates ginger as freely importable under HS 0910.11 (fresh) and 0910.12 (dry). The friction is at implementation (customs officers, plant quarantine field decisions) rather than in DGFT notifications.

### 2.7 Current Market State (Jul 2026)

- **FY 2024/25 saw a sharp decline** — Mechi customs ginger exports −59.7% YoY per Rising Nepal Daily. This is consistent with Indian domestic ginger price collapse (Jan 2025 Times of India: Rs 120 → Rs 25/kg in a year), removing the arbitrage that had fuelled the 2023 boom.
- **Farm-side stress is high.** Nepal ginger farmers in 2024–25 are in a repeat of the 2016–17 pattern: previous boom drew acreage back in, then Indian recovery collapsed the price.
- **No formal border ban** as of Jul 2026, but functional exports are weak.
- **Latest cited wholesale reference:** Rs 240–250/kg was the mid-2023 record; last documented 2025 references suggest ~Rs 25–60/kg farmgate range in western districts. **No reliable Jul-2026 spot quote found in searched sources.**

### 2.8 Key Players & Associations

- **Ginger Production Cooperative Association** (Krishna Bahadur GC, president as of 2022) — Palpa-based farmer cooperative.
- **Nepal Herbs Traders Committee** — Tanka Prasad Sharma, general secretary (2016).
- **Nepalgunj Chamber of Commerce and Industry** — Krishna Prasad Shrestha, president (2016).
- **Alam Traders** (Nepalgunj); **Ranu Traders** (Lucknow, India) — named in 2016 border-block episode.
- **Palpa women's cooperative** (Galda, Nisdi rural municipality) — new EU exporter — [KP 9 Feb 2025](https://kathmandupost.com/money/2025/02/09/ginger-and-beans-from-palpa-find-european-buyers).
- **Rural Economic Development Association (REDA)** — Lila Bahadur Karki, executive director — Palpa value-chain organiser.
- **Indian buyer concentration.** Buyers are dispersed: Naxalbari processors are dozens of small firms; Kolkata, Patna, Delhi wholesalers likewise. No single dominant Indian firm. This is *unlike* cardamom where a handful of large re-exporters dominate — ginger buyer fragmentation is one reason prices are so volatile.

### 2.9 Price Drivers Ranked

1. **India-side domestic production.** By far the top driver. When Indian ginger crop fails (2013, 2023), Nepal price spikes 3–6×. When Indian crop recovers (2016, 2025), Nepal price collapses. Data: Indian Karnataka/Kerala/NE ginger acreage and disease outbreaks are the single most predictive external signal.
2. **India-side border enforcement / quarantine discretion.** 2016, 2017, 2020 all show that a change in customs enforcement at Kakarvitta/Nepalgunj/Panitanki can crash farmgate prices within weeks.
3. **Perishability constraint.** Fresh ginger cannot be stored more than a few weeks without cold-chain (which Nepal lacks). This eliminates the price-smoothing that hoarding would provide in cardamom.
4. **Middleman/aggregator margin.** Farmgate:cross-border ratio verified at 1:3–1:4 (Rs 40 farmgate → Rs 160 cross-border in 2020). Middleman appetite to buy is itself a leading indicator.
5. **INR/NPR-tied currency effects.** Modest — NPR peg to INR removes most FX volatility but Indian buyers' USD-earning exports (Ayurveda products to US/Gulf) do transmit some effect.
6. **Weather / monsoon disease pressure in Nepal.** Rhizome rot and bacterial wilt cycles affect Palpa and eastern hills. Less first-order than India-side factors.
7. **Global spice-trade demand (fringe).** EU direct-export pilots (2024–25) are so small they do not move the aggregate price.

---

## 3. Broom Grass (Amriso / Kucho / *Thysanolaena maxima*)

### 3.1 Production Geography

**Nepal — primary districts.** Broom grass is grown across a much wider band of districts than either cardamom or ginger, spanning eastern hills, central hills, and pockets of the western mid-hills. The Nepal Broom Association lists cultivation in: **Taplejung, Panchthar, Ilam, Khotang, Bhojpur, Terhathum, Jhapa, Sunsari, Sankhuwasabha, Kavre, Sindhupalchok, Dolakha, Nuwakot, Dhading, Lamjung, Syangja, Palpa** [HimalPress 1 Aug 2024](https://en.himalpress.com/broom-grass-exports-surge-to-rs-1-32-billion/). It grows well up to 2,000 m altitude in tussocks on marginal/degraded slopes [Wikipedia: Thysanolaena](https://en.wikipedia.org/wiki/Thysanolaena).

**Rest of the world.** Native to South/Southeast Asia (Nepal, India, Bhutan, Bangladesh, Myanmar, Thailand). Also cultivated in Darjeeling and Sikkim (India), where it has a longer domestication history — [ResearchGate Darjeeling Himalaya broomgrass study](https://www.researchgate.net/publication/256437759_Ecology_and_economics_of_domestication_of_non-timber_forest_products). No FAO trade-code aggregation for broom grass — it does not appear as a distinct HS code, which is one reason global comparative data is thin.

**Approximate annual production.** Two dramatically different numbers exist, and the gap is itself a critical fact for the forecasting system:
- **Nepal Broom Association estimate: 180,000 tonnes/year** (based on association studies).
- **Department of Customs export data: ~13,500 tonnes/year exported** in FY 2023/24.

Even accounting for the association's own claim that ~15% is consumed domestically, association-production (~180,000 t) is >10× recorded exports (~14,000 t). This is either:
- Massive under-reporting of exports (likely — broom grass is bulky, low-value-per-kg, and easy to move informally across the porous eastern border),
- Association production estimate is inflated,
- Or the association number counts standing biomass, not marketable broom-quality panicles.

The forecasting system must acknowledge this ~10× data uncertainty. [HimalPress 1 Aug 2024](https://en.himalpress.com/broom-grass-exports-surge-to-rs-1-32-billion/).

**Farmers.** 100,000+ farmers involved across all producing districts per Nepal Broom Association (Ibid.). A Chepang-community project in southern Nepal reported 1,610 households earning NPR 20,000–40,000/yield [GlobalGiving Bighnaharta Nepal project](https://www.globalgiving.org/projects/help-marginalized-community-to-mitigate-landslides/).

### 3.2 Trade Flow & Price Discovery

**Export ratio.** ~85% of production exported per the association (i.e., 15% consumed domestically). This is a claim, not a customs statistic, but is consistent with the crop's use as broom raw material at export scale.

**Export destinations — near-total India dependence.**
- **FY 2023/24 and FY 2022/23: 100% of formal exports went to India** [HimalPress 1 Aug 2024](https://en.himalpress.com/broom-grass-exports-surge-to-rs-1-32-billion/).
- **Bangladesh formerly a major buyer**, but volumes stopped 2–3 years before Aug 2024 (i.e., ~FY 2021/22). Nepal Ministry of Agriculture and Livestock Development spokesman confirmed "diplomatic efforts underway to resume broom grass exports to Bangladesh" (Aug 2024). Nepal also asked Bangladesh in Oct 2019 trade talks to allow broom grass, cardamom and yarn without hurdles — [Kathmandu Post 22 Oct 2019](https://kathmandupost.com/money/2019/10/22/bangladesh-keen-on-funding-20-hydropower-projects-in-nepal). This has not been fully resolved.

**Export volume/value trajectory:**

| Fiscal Year | Value (Rs) | Volume (tonnes) | Source |
|-------------|-----------|-----------------|--------|
| FY 2017/18 | Rs 52 million | — | HimalPress |
| FY 2018/19 | Rs 405.73 million | — | HimalPress |
| FY 2019/20 | Rs 557.4 million | — | HimalPress |
| FY 2020/21 | Rs 658.81 million | — | HimalPress |
| FY 2021/22 | Rs 699.8 million | — | HimalPress |
| FY 2022/23 | Rs 1.08 billion | 13,978 t | HimalPress |
| **FY 2023/24** | **Rs 1.32 billion** | **13,562 t** | HimalPress |
| FY 2024/25 (Mechi customs 11 mo) | **−15.2% YoY** | — | [Rising Nepal Daily](https://risingnepaldaily.com/news/64004) |

Six-year value growth from FY 2017/18 to FY 2023/24 = **~25× nominal**. This is the fastest-growing export series among the three commodities.

**Border checkpoints.**
- **Kakarvitta (Mechi)** — dominant. Q1 FY 2080-81 (2023/24) alone: 2,417 MT worth Rs 290 million crossed at Kakarvitta [Nepal Desk 29 Nov 2023](https://nepaldesk.com/news/koshi-provinces-cash-crop-boom-2080-81).
- **Panitanki (India side)** — feeds Siliguri broom manufacturers.
- **Bhairahawa/Birgunj** — minor.
- The 2020 Panitanki halt affected broom grass trucks explicitly [Kathmandu Post 22 Jun 2020](https://kathmandupost.com/money/2020/06/22/india-continues-to-halt-the-movement-of-nepali-cargo-trucks-at-panitanki-border-point).

**Physical price-discovery hubs.** No formal auction market exists. Trade is bilateral between Nepali collectors and Indian buyers, with Siliguri and Kolkata as the destination processing centres. There is **no daily reference price** for broom grass. Prices are stated only in aggregate per-tonne terms in annual reports.

**Formal vs informal split.** Almost certainly heavily informal — the 10× gap between association-reported production and customs-reported exports strongly suggests significant under-declaration or unrecorded cross-border flow. However, no primary source *quantifies* the informal share. Flag: this is a material uncertainty for any Nepal-side supply model.

### 3.3 Grading & Quality Dimensions

**Does a grading system exist? — Answer: essentially NO, in current market practice.**

Multiple searches (`Nepal amriso broom grass grade quality standard classification specification`) turned up:
- No Nepal Standard (NS) for broom grass (checked the Nepal Standards register — no broom grass entry in the list of 196 NS covering common commodities).
- No Spices Board / trade-body classification.
- No commodity exchange grade sheet.
- Academic sources discuss the crop ecologically but not in terms of tradable grades.

**Informal quality differentiation** — traders visually assess:
- Panicle length and density,
- Straw colour (green-tinged premium vs. brown/faded discount),
- Fibre pliability,
- Freshness of harvest (Rajkumar Karki, Nepal Broom Association president: "Broom grass must be sold in the same year it is produced. If it gets old, the quality deteriorates" [HimalPress 1 Aug 2024](https://en.himalpress.com/broom-grass-exports-surge-to-rs-1-32-billion/)).

**Implication for the forecasting system:** unlike cardamom (which has clean Bold/Jumbo Jet/Ordinary spot prices) and even unlike ginger (which has a rough east-vs-west quality split), broom grass forecasting can operate on a single-price series only. There is no grade-level granularity to model.

### 3.4 Seasonality & Harvest Calendar

**Harvest.** Winter, **January to March** [Wikipedia: Thysanolaena](https://en.wikipedia.org/wiki/Thysanolaena). The crop is cut at the panicle stage while heads are still fresh; delay reduces quality quickly. Six-year plantation cycle with five annual harvests [ResearchGate Darjeeling broomgrass study](https://www.researchgate.net/publication/256437759_Ecology_and_economics_of_domestication_of_non-timber_forest_products).

**Trade seasonality.** Because product must be sold in-year, most exports happen January–April with a long tail through the year as processed brooms move out.

**Festival cycles.** None documented as materially moving broom grass price. Household broom demand in India is spread across the year with mild peaks around Diwali/spring cleaning festivals but this is not documented as a price driver at wholesale.

### 3.5 Historical Price Shocks

**No verified major single-shock event in the last 10 years** — searches for shocks turned up no specific price crash article for broom grass. What we do have:
- **FY 2024/25 volume decline (Mechi customs −15.2% YoY)** — [Rising Nepal Daily](https://risingnepaldaily.com/news/64004). Cause unspecified.
- **~FY 2021/22 loss of Bangladesh market** — an export destination shock; volumes to Bangladesh fell to zero. This did not visibly crash total exports (Nepal-India volumes absorbed the shift) but it structurally increased India-single-buyer risk.
- **June 2020 Panitanki halt** — affected all Nepali cargo including broom grass; short-duration, resolved.
- **2015 earthquake / 2017 landslides** — anecdotally boosted broom grass planting as a slope-stabilisation crop, contributing to the export boom that started FY 2018/19.

**Assessment:** broom grass has been in a *secular uptrend* since ~2018 with no clear negative shocks. This is unusual — either the market has genuinely been calm, or the reporting is incomplete because no daily-price series exists to detect shocks.

### 3.6 Regulatory & Policy

**Nepal-side.** Broom grass is on the NTIS priority list. No export duty. Government agriculture-ministry data on production/area is described as inaccurate by the Ministry's own spokesperson (Aug 2024 HimalPress).

**India-side.** No SPS regime specific to broom grass. Freely importable. Not on DGFT restricted list.

**Bangladesh-side.** Import duties/tariff structure has been the primary barrier since ~2021. Not a formal ban — a tariff-driven halt.

**No documented DGFT restricted-item list changes affecting broom grass in the past 10 years.**

### 3.7 Current Market State (Jul 2026)

- FY 2023/24 export record of Rs 1.32 billion / 13,562 t is the latest full-year data.
- Rising Nepal Daily reports Mechi customs broom grass exports −15.2% YoY through 11 months of FY 2024/25.
- No public daily or weekly reference price.
- No active border ban.
- Bangladesh export path remains functionally blocked.

### 3.8 Key Players & Associations

- **Nepal Broom Association** — Rajkumar Karki, president. Lead industry voice; publishes production estimates.
- **Bighnaharta Nepal** — NGO working with Chepang community in southern hills; planted 900,000 broom grass saplings [GlobalGiving](https://www.globalgiving.org/projects/help-marginalized-community-to-mitigate-landslides/).
- **WWF Nepal** — supports broom grass in landslide-mitigation contexts.
- **Ministry of Agriculture and Livestock Development** — Dr. Hari Bahadur Karki, spokesperson (2024).
- **Indian buyer concentration.** Buyers concentrate in Siliguri and Kolkata where brooms are manufactured for retail. Buyer names are not publicly reported. Buyer fragmentation appears high — like ginger, unlike cardamom.

### 3.9 Price Drivers Ranked

Given the paucity of daily price data, this ranking is more inferential than for cardamom/ginger:

1. **India-side broom manufacturer demand.** Household broom demand in India is the dominant sink; when Indian manufacturers restock, prices rise; when they hold inventory, prices soften.
2. **Bangladesh market access.** Structural — re-opening Bangladesh would materially raise floor prices; continued closure keeps single-buyer risk elevated.
3. **Kakarvitta-Panitanki border friction.** Since 100% of formal exports go through Mechi corridor, any disruption hits directly.
4. **Nepal supply — plantation maturation lags.** Six-year plantation cycle means 2018–2019 plantings are now producing peak yields; a wave of new plantings could raise 2028–2030 supply.
5. **Substitute/competing brooms in India.** Plastic and synthetic-fibre brooms are a slow-moving substitute pressure at the retail level.
6. **Domestic Nepal demand.** ~15% of production; grows slowly with urbanisation; not a first-order driver.
7. **Weather / slope-stability incentives.** Post-earthquake and post-landslide policy has favoured broom grass planting; this is a supply-side driver on a multi-year horizon.

---

## 4. Cross-Cutting Observations for System Design

### 4.1 Data Availability Asymmetry

| Commodity | Daily price data | Grade granularity | Border-checkpoint volume data |
|-----------|-----------------|-------------------|-------------------------------|
| Large Cardamom | India-side yes (Spices Board Singtam/Gangtok/Siliguri, Badadana/Chotadana). Nepal-side occasional trader quotes via KP articles. | 3 Nepal grades + 2 India grades | Yes via DoC / Kakarvitta PQO |
| Ginger | Weekly agri-market quotes at Dharan/Gaighat/Birtamod via KP articles; no consolidated public daily feed | Fresh vs dried (sutho) only; no grade series | Yes via DoC / plant quarantine offices |
| Broom Grass | **None public** | **None** | Yes via DoC, but ~10× under vs association estimates |

### 4.2 Price-Discovery Hubs (Consolidated)

| Hub | Country | Commodities | Role |
|-----|---------|-------------|------|
| Birtamod (Jhapa) | Nepal | Cardamom (principal), Ginger (Mechi corridor) | Primary Nepal-side hub |
| Dharan | Nepal | Ginger (Dhankuta/Sankhuwasabha) | Secondary ginger hub |
| Gaighat (Udayapur) | Nepal | Ginger (Udayapur/Khotang) | Feeder market |
| Butwal / Tansen | Nepal | Ginger (Palpa) | Western regional |
| Nepalgunj | Nepal | Ginger (mid-western) | Border-adjacent |
| Naxalbari | India (WB) | Ginger processing | Primary re-processor for Nepali ginger |
| Siliguri | India (WB) | Cardamom, broom grass, ginger | India-side wholesale gateway |
| Singtam | India (Sikkim) | Cardamom (Badadana focus) | Spices Board auction |
| Gangtok | India (Sikkim) | Cardamom (both grades) | Spices Board auction |
| Delhi (Khari Baoli) | India | Cardamom | Onward to Pakistan / Gulf |
| Amritsar | India | Cardamom | Border re-export to Pakistan |
| Kolkata | India | Ginger, broom grass | Retail-supply gateway |
| Patna / Bihar mandis | India | Ginger | Regional distribution |

### 4.3 Consolidated Regulatory Watchlist

The system should track:
- **Kakarvitta Plant Quarantine Office notifications** — first sign of any phytosanitary friction.
- **Panitanki border news** — West Bengal Police / Indian customs actions.
- **DGFT circulars** — for HS 0908.31 (large cardamom), HS 0910.11/12 (ginger fresh/dry), HS 1401.90 (broom grass, if coded).
- **Indian Spices Board announcements** — auction schedule and daily prices.
- **India Ministry of Agriculture press releases** on national ginger production, disease outbreaks in Kerala/Karnataka.
- **Nepal Trade and Export Promotion Centre (TEPC)** monthly export data.
- **Nepal Department of Customs** monthly commodity tables.
- **Kathmandu Post "Money" section** — leading Nepal-side trade news reporting on all three commodities.

---

## 5. Data Confidence

### 5.1 What Was Verified with High Confidence

- **All FY 2025/26 record cardamom export figures** (6,034 t / Rs 12.01 billion in first 11 months) — verified from primary Kathmandu Post article citing customs data, 23 June 2026.
- **All Nepal-side cardamom trader grades and Dec 2025 prices** — verified from FLCEN President Deepak Nepal via Kathmandu Post, 27 Dec 2025.
- **India-side cardamom grades (Badadana/Chotadana) and June 2026 spot prices at Singtam/Gangtok/Siliguri** — verified from Spices Board of India daily data feed.
- **January 2016 India ginger border-block episode** — verified from Kathmandu Post primary report from Banke, 9 January 2016, including named traders (Alam Traders, Ranu Traders), tonnage returned (26 t), and full-year context (FY 2014/15 exports of 24,548 t).
- **FY 2016/17 ginger price trough (Rs 10–15/kg vs FY 2012/13 peak of Rs 170/kg)** — verified from Kathmandu Post 3 July 2023.
- **FY 2020 COVID-era ginger crash** — verified from multiple KP articles (July 2020 and August 2020).
- **Palpa 95% ginger production plunge** — verified from Kathmandu Post 15 Feb 2022, including named farmers and REDA source.
- **FY 2023/24 broom grass exports Rs 1.32 billion / 13,562 tonnes, and full 6-year value trajectory from Rs 52 million (FY 2017/18)** — verified from HimalPress 1 Aug 2024 citing Department of Customs data.
- **FY 2024/25 sharp declines at Mechi customs: ginger −59.7%, broom grass −15.2%** — verified from Rising Nepal Daily.

### 5.2 What Was Partially Verified (Sources Agree Loosely)

- **Nepal share of global cardamom production.** 52% (KP Jun 2026) vs 68% (KP Dec 2025). Both from FLCEN-adjacent reporting; the 52% figure is more consistent with academic sources and is more defensible. Flagged.
- **Cardamom cultivated area.** 16,382 ha (government data, KP Jun 2026) vs 18,000 ha including new plantings (FLCEN, KP Dec 2025) vs 18,748 ha (academic, 2019). All within ±15% — acceptable.
- **Broom grass total production.** Nepal Broom Association: 180,000 t/year. Department of Customs: 13,562 t exported/year. The 10× gap is unresolved — cannot be verified from public sources. **This is the single largest data-uncertainty in this study.**
- **Nepal ginger annual production.** Not directly cited in a recent single source; inferred from export data + domestic consumption. Estimates in academic sources ~285,000 t but figures vary widely.

### 5.3 What Could NOT Be Verified

- **"SD" grade for cardamom (from user's spec).** Not found in any primary source. FLCEN's three-grade taxonomy is Bold / Jumbo Jet / Ordinary — no "SD." Possibly a variant of "Seed Damaged" used regionally, but no source confirmed this. **Flag: user spec appears wrong here.**
- **"AGEB / super-bold" for Nepali large cardamom.** These are Small Green Cardamom (Kerala) grades — do not apply to *Amomum subulatum*. User spec appears to conflate species. **Flag: user spec is wrong here.**
- **Precise informal-trade share for any of the three commodities.** No cited quantitative estimate found.
- **Live July 2026 daily spot prices for ginger and broom grass at Nepal-side markets.** No public daily feed exists.
- **Cardamom average annual price series pre-2020 in a single citable dataset.** Only discrete price points (2014, 2016, 2018, 2022 etc.) from news articles, not a continuous series.
- **India's specific DGFT notifications used to block Nepali ginger in 2016/2017.** No formal published notification cited — enforcement was informal at customs officer level.
- **Bhutan's exact share of global large-cardamom production.** Given as 11% by one source but this is a residual, not a Bhutan-primary statistic.
- **A daily or weekly Amriso/broom grass price at any market.** Does not appear to exist publicly.
- **Named Indian buyer firms for any of the three commodities.** Not publicly reported; buyer landscape is opaque.

### 5.4 Source Tier Legend (used inline above)

| Tier | Type | Examples |
|------|------|----------|
| 1 | Official government/statutory | Spices Board of India, Nepal Department of Customs, TEPC, FAO |
| 2 | Trade body | FLCEN, Nepal Broom Association, Nepal Herbs Traders Committee |
| 3 | News (mainstream, cited) | Kathmandu Post, Nepali Times, HimalPress, Rising Nepal Daily, Times of India |
| 4 | Academic peer-reviewed | Springer, BiomedCentral, ResearchGate journal articles |
| 5 | Aggregator / commercial | Nepal Desk, Tendata, Trend Economy, Wikipedia |

The majority of citations in this document are Tier 1 (Spices Board, DoC via HimalPress and KP) and Tier 3 (Kathmandu Post — a Tier 3 outlet that repeatedly cites Tier 1 primary data). Tier 4 academic sources have been used for structural/methodological framing (post-harvest, cultivar taxonomy) but rarely for point figures.

### 5.5 Access Dates

All web sources were accessed **3 July 2026** unless otherwise noted. Kathmandu Post URLs are direct-permalink and dated at the article header; HimalPress and Rising Nepal Daily articles are dated 1 Aug 2024 and mid-2025 respectively; Spices Board India daily price data reflects the most recent auction dates (25 Jun 2026 for large cardamom Singtam Badadana; 11 Jun 2026 for Gangtok / Siliguri).

---

*End of Track 1 — Market & Commodity Analysis.*
