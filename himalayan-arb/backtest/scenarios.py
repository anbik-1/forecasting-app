"""Hand-compiled historical shock scenarios.

Every event cites a specific source in
``aidlc-docs/inception/research/01-market-analysis.md``.  Where a specific
date is not given in the source material we use a best-available
approximation, mark ``approximate=True``, and note the approximation in the
event ``description``.

pre-event context facts
-----------------------
Each event carries ``pre_event_context_facts`` — a list of synthetic
:mod:`price_facts`-shaped dicts representing the trailing history the
forecast agent would have had access to N days before ``event_date``.  Two
disciplines are enforced by :mod:`backtest.harness`:

1. Every fact's ``event_date`` (and derived ``fetch_datetime``) is strictly
   older than the parent event's ``event_date``.
2. The ``source_tier`` profile matches what was realistically available at
   that historical moment (Tier 1 official price feeds simply did not exist
   for Nepali ginger farmgate in 2016, so those events are seeded with
   Tier 3-4 press-report facts).

The rules layer (:mod:`forecast.rules`) computes a 7-day and 14-day moving
average.  To be able to fire a directional call at all it needs
:data:`forecast.rules.MIN_FACTS_FOR_SIGNAL` facts (5) in the trailing 21
days and at least 14 facts to have a defined MA14 — so we seed ~15-20
facts per event covering the trailing month.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from backtest.schemas import BacktestEvent, BacktestScenario

# --------------------------------------------------------------------------- #
# Helpers to build synthetic pre-event fact profiles                            #
# --------------------------------------------------------------------------- #


def _linear_price_series(
    end_date: date,
    days: int,
    start_price: float,
    end_price: float,
) -> list[tuple[date, float]]:
    """Return ``days`` daily samples ending at ``end_date - 1`` linearly
    interpolated from ``start_price`` (oldest) to ``end_price`` (newest).

    The newest sample is stamped ``end_date - 1`` day, i.e. strictly before
    ``end_date`` — this is the point-in-time discipline.
    """
    if days < 1:
        return []
    if days == 1:
        return [(end_date - timedelta(days=1), end_price)]
    step = (end_price - start_price) / (days - 1)
    out: list[tuple[date, float]] = []
    for i in range(days):
        d = end_date - timedelta(days=days - i)
        out.append((d, round(start_price + step * i, 2)))
    return out


def _make_facts(
    event_date: date,
    commodity: str,
    grade: str,
    unit: str,
    location: str,
    source_tier: int,
    confidence: str,
    source_url: str,
    price_series: list[tuple[date, float]],
    note: str,
) -> list[dict[str, Any]]:
    """Turn a list of ``(date, price)`` tuples into ``price_facts`` dicts.

    Every dict includes ``fetch_datetime`` = ``event_date - lead_time`` (set
    by the harness) — we stamp it here as ``date`` at midnight UTC so it is
    strictly older than the event.
    """
    return [
        {
            "commodity": commodity,
            "grade": grade,
            "value_numeric": price,
            "unit": unit,
            "location": location,
            "event_date": d,
            # fetch_datetime is intentionally set to the event_date of the fact
            # itself (not the shock event_date); harness enforces
            # ``fetch_date <= event_date_of_shock - 1``.
            "fetch_date": d,
            "source_url": source_url,
            "source_tier": source_tier,
            "confidence": confidence,
            "extraction_note": note,
        }
        for d, price in price_series
    ]


# --------------------------------------------------------------------------- #
# GINGER events                                                                #
# --------------------------------------------------------------------------- #

# E1 — 2016-Q2 Ginger price collapse start.
# Research/01 §2.5: "FY 2012/13 Peak Rs 170/kg" → "FY 2016/17 Rs 10-15/kg
# (verified trough)".  The India-side blockade was 2016-01-09; downstream
# collapse dragged through 2016.  We use 2016-04-15 as the "Q2 collapse
# start" checkpoint (approximate — the research does not name a specific
# Q2 date; §2.5 documents rolling collapse through the year).
#
# Pre-event price series is deliberately FLAT: the collapse was
# policy-driven; a farmer/agent watching only spot prices 3 days before
# Apr 15 2016 would have seen weak signal (post-Jan-ban prices had
# stabilised temporarily before the deeper collapse).  This honestly
# reflects that momentum alone cannot detect policy shocks.
_E1_DATE = date(2016, 4, 15)
_E1_FACTS = _make_facts(
    event_date=_E1_DATE,
    commodity="ginger",
    grade="fresh",
    unit="NPR/kg",
    location="birtamod",
    source_tier=3,
    confidence="medium",
    source_url="research://01-market-analysis.md#2.5",
    # Near-flat series ~ Rs 105 → 100 in the 20 days before the checkpoint;
    # the crash was policy-triggered, not gradually-momentum-visible.
    price_series=_linear_price_series(_E1_DATE, days=20, start_price=105.0, end_price=100.0),
    note="Pre-collapse trajectory reconstructed as near-flat — the shock was policy-driven (Jan-2016 border block); momentum alone should NOT have fired.",
)

# E2 — 2016-12 mid-collapse checkpoint.  Prices are now decisively broken.
_E2_DATE = date(2016, 12, 15)
_E2_FACTS = _make_facts(
    event_date=_E2_DATE,
    commodity="ginger",
    grade="fresh",
    unit="NPR/kg",
    location="birtamod",
    source_tier=3,
    confidence="medium",
    source_url="research://01-market-analysis.md#2.5",
    # Continued decline: Rs ~90 → ~50 over prior 20 days.
    price_series=_linear_price_series(_E2_DATE, days=20, start_price=90.0, end_price=50.0),
    note="Mid-collapse trajectory; KP 19-Jun-2017 retrospectively documents Rs 5-10/kg trough.",
)

# E3 — 2020-03 India border quarantine on Nepali ginger.
# Research/01 §2.5 cites Jul 2020 "COVID border-restriction crash" and
# Panitanki truck halts starting Jun 2020.  We anchor at 2020-06-22 (KP
# article date) as the border-quarantine kickoff — approximate.
_E3_DATE = date(2020, 6, 22)
_E3_FACTS = _make_facts(
    event_date=_E3_DATE,
    commodity="ginger",
    grade="fresh",
    unit="NPR/kg",
    location="birtamod",
    source_tier=2,
    confidence="medium",
    source_url="research://01-market-analysis.md#2.5",
    # Pre-crash flat-to-slightly-declining series Rs 80 → 70.
    price_series=_linear_price_series(_E3_DATE, days=20, start_price=80.0, end_price=72.0),
    note="Pre-COVID-crash flat series; KP 22-Jun-2020 documents Panitanki truck halts.",
)

# E4 — 2020-08 continued border restriction (persistent).
_E4_DATE = date(2020, 8, 27)
_E4_FACTS = _make_facts(
    event_date=_E4_DATE,
    commodity="ginger",
    grade="fresh",
    unit="NPR/kg",
    location="birtamod",
    source_tier=3,
    confidence="medium",
    source_url="research://01-market-analysis.md#2.5",
    # Continued suppressed prices post-Jul-2020 crash.
    price_series=_linear_price_series(_E4_DATE, days=20, start_price=45.0, end_price=35.0),
    note="Sustained low prices post COVID crash; KP 27-Aug-2020 middleman article.",
)

# E5 — 2021-Q2 Ginger recovery begins post-restriction ease.
# Research/01 §2.5 documents the eventual recovery culminating in the 2023
# Rs 240-250/kg record.  We anchor recovery start at 2021-05-15
# (approximate — the research does not pin a specific Q2 2021 date).
#
# Pre-event series is deliberately near-flat: 20 days *before* the recovery
# starts, the momentum signal would have been very weak.  This honestly
# reflects the "leading indicator" limit of price-momentum alone.
_E5_DATE = date(2021, 5, 15)
_E5_FACTS = _make_facts(
    event_date=_E5_DATE,
    commodity="ginger",
    grade="fresh",
    unit="NPR/kg",
    location="birtamod",
    source_tier=3,
    confidence="medium",
    source_url="research://01-market-analysis.md#2.5",
    # Weak signal: Rs 50 → 53 (6% rise over 20 days, sub-3% momentum band).
    price_series=_linear_price_series(_E5_DATE, days=20, start_price=50.0, end_price=53.0),
    note="Near-flat pre-recovery series — early recovery is not detectable by 20d momentum alone.",
)


# --------------------------------------------------------------------------- #
# CARDAMOM events                                                              #
# --------------------------------------------------------------------------- #

# E6 — 2018-Q4 cardamom price trough begins.
# Research/01 §1.5: "2018 Rs 850/kg (-68% from peak)" and mid-2022 trough
# at Rs 700/kg — a long slow slide.  We anchor Q4 2018 at 2018-11-15
# (approximate; §1.5 does not name a specific 2018 Q4 date).
_E6_DATE = date(2018, 11, 15)
_E6_FACTS = _make_facts(
    event_date=_E6_DATE,
    commodity="large_cardamom",
    grade="bold",
    unit="NPR/kg",
    location="birtamod",
    source_tier=2,
    confidence="medium",
    source_url="research://01-market-analysis.md#1.5",
    # Series drifting down: Rs 1200 → 900 over prior 20 days.
    price_series=_linear_price_series(_E6_DATE, days=20, start_price=1200.0, end_price=900.0),
    note="Approximate — §1.5 gives only annual snapshot Rs 850/kg for 2018.",
)

# E7 — 2022-Q3 cardamom trough continuation.
# Research/01 §1.5: "mid-July 2022 Rs 700/kg trough".  We use 2022-07-15
# as the anchor for the trough itself.
_E7_DATE = date(2022, 7, 15)
_E7_FACTS = _make_facts(
    event_date=_E7_DATE,
    commodity="large_cardamom",
    grade="bold",
    unit="NPR/kg",
    location="birtamod",
    source_tier=2,
    confidence="medium",
    source_url="research://01-market-analysis.md#1.5",
    # Trough plateau: Rs 730 → 705 (near-flat, slightly declining).
    price_series=_linear_price_series(_E7_DATE, days=20, start_price=730.0, end_price=705.0),
    note="§1.5 confirms mid-July 2022 as the multi-year trough.",
)

# E8 — 2025-Q1 cardamom export surge start.
# Research/01 §1.5 documents "Dec 2024 Rs 1,250 -> higher on Ramadan demand"
# and Nepali Times 2025-08-20 Rs 2,350/kg 7-year high.  We anchor Q1 2025
# surge kickoff at 2025-01-15 (approximate — the research shows Dec 2024
# was already surging).
_E8_DATE = date(2025, 1, 15)
_E8_FACTS = _make_facts(
    event_date=_E8_DATE,
    commodity="large_cardamom",
    grade="bold",
    unit="NPR/kg",
    location="birtamod",
    source_tier=2,
    confidence="high",
    source_url="research://01-market-analysis.md#1.5",
    # Rising trajectory Rs 1,250 → 1,650 over prior 20 days.
    price_series=_linear_price_series(_E8_DATE, days=20, start_price=1250.0, end_price=1650.0),
    note="Approximate — §1.5 pins Dec 2024 as the start of Ramadan-driven surge.",
)

# E9 — 2025-Q2 sustained surge.
# Research/01 §1.5: "Dec 2025 Bold Rs 2,600" and the FY 2025/26 record.
# We anchor Q2 2025 sustained-surge at 2025-05-15 (approximate).
_E9_DATE = date(2025, 5, 15)
_E9_FACTS = _make_facts(
    event_date=_E9_DATE,
    commodity="large_cardamom",
    grade="bold",
    unit="NPR/kg",
    location="birtamod",
    source_tier=2,
    confidence="high",
    source_url="research://01-market-analysis.md#1.5",
    # Continued rise Rs 1,900 → 2,200 in prior 20 days.
    price_series=_linear_price_series(_E9_DATE, days=20, start_price=1900.0, end_price=2200.0),
    note="Approximate — Q2 2025 continuation of Q1 surge; magnitudes bracket Dec 2025 Rs 2,600 report.",
)


# --------------------------------------------------------------------------- #
# AMRISO / BROOM GRASS events                                                  #
# --------------------------------------------------------------------------- #

# NOTE: research/01 §3.5 explicitly states "No verified major single-shock
# event in the last 10 years" for broom grass — the only price signals are
# a slow multi-year uptrend and a FY 2024/25 -15.2% YoY export-volume
# decline (cause unspecified).  This is a GENUINE DATA GAP.
#
# We seed no broom-grass events (E10-E12 omitted) and document the gap in
# the report.  This is deliberate; hallucinating shocks that the research
# does not support would violate the discipline gate.

_BROOM_GRASS_GAP_NOTE: str = (
    "No verified broom-grass shock events in research/01 §3.5 — the only "
    "documented price signal is a slow multi-year uptrend. E10-E12 slots "
    "intentionally left empty; this is a known data-quality gap."
)


# --------------------------------------------------------------------------- #
# Event objects                                                                #
# --------------------------------------------------------------------------- #

E1 = BacktestEvent(
    event_id="E1",
    name="Ginger 2016-Q2 collapse start (Rs 170 → Rs 10-15/kg trajectory)",
    commodity="ginger",
    grade="fresh",
    event_date=_E1_DATE,
    expected_direction="down",
    expected_magnitude="sharp",
    actual_movement_pct=-0.90,
    actual_days_to_move=365,
    horizon="2w",
    description=(
        "Q2 2016 checkpoint in the Rs 170 → Rs 10-15/kg 12-month collapse "
        "triggered by the Jan-2016 India border-block and subsequent oversupply "
        "(research/01 §2.5). Exact Q2 date approximate — the research documents "
        "the collapse as rolling across FY 2016/17."
    ),
    source_reference="aidlc-docs/inception/research/01-market-analysis.md §2.5",
    approximate=True,
    pre_event_context_facts=_E1_FACTS,
)

E2 = BacktestEvent(
    event_id="E2",
    name="Ginger 2016-12 mid-collapse checkpoint",
    commodity="ginger",
    grade="fresh",
    event_date=_E2_DATE,
    expected_direction="down",
    expected_magnitude="sharp",
    actual_movement_pct=-0.50,
    actual_days_to_move=180,
    horizon="2w",
    description=(
        "Mid-collapse checkpoint: prices heading toward the Rs 5-15/kg trough. "
        "Research/01 §2.5 confirms rolling collapse through FY 2016/17."
    ),
    source_reference="aidlc-docs/inception/research/01-market-analysis.md §2.5",
    approximate=True,
    pre_event_context_facts=_E2_FACTS,
)

E3 = BacktestEvent(
    event_id="E3",
    name="Ginger 2020-06 COVID border quarantine",
    commodity="ginger",
    grade="fresh",
    event_date=_E3_DATE,
    expected_direction="down",
    expected_magnitude="moderate",
    actual_movement_pct=-0.60,
    actual_days_to_move=30,
    horizon="2w",
    description=(
        "Panitanki truck halts begin under COVID border-friction (§2.5). "
        "Magnitude escalates to 'sharp' over the following weeks (see E4). "
        "Date pinned to KP 22-Jun-2020 article publication."
    ),
    source_reference="aidlc-docs/inception/research/01-market-analysis.md §2.5",
    pre_event_context_facts=_E3_FACTS,
)

E4 = BacktestEvent(
    event_id="E4",
    name="Ginger 2020-08 continued border restriction",
    commodity="ginger",
    grade="fresh",
    event_date=_E4_DATE,
    expected_direction="down",
    expected_magnitude="sharp",
    actual_movement_pct=-0.70,
    actual_days_to_move=60,
    horizon="2w",
    description=(
        "Persistent low prices; middleman markup article KP 27-Aug-2020 "
        "documents Rs 40 farmgate vs. Rs 160 cross-border. Border still "
        "friction-heavy."
    ),
    source_reference="aidlc-docs/inception/research/01-market-analysis.md §2.5",
    pre_event_context_facts=_E4_FACTS,
)

E5 = BacktestEvent(
    event_id="E5",
    name="Ginger 2021-Q2 recovery begins",
    commodity="ginger",
    grade="fresh",
    event_date=_E5_DATE,
    expected_direction="up",
    expected_magnitude="moderate",
    actual_movement_pct=0.50,
    actual_days_to_move=120,
    horizon="2w",
    description=(
        "Recovery leg leading to 2023 Rs 240-250/kg record. Exact Q2 2021 "
        "date approximate — inferred from §2.5's silent gap between 2020 "
        "crash and 2023 record."
    ),
    source_reference="aidlc-docs/inception/research/01-market-analysis.md §2.5",
    approximate=True,
    pre_event_context_facts=_E5_FACTS,
)

E6 = BacktestEvent(
    event_id="E6",
    name="Cardamom 2018-Q4 trough begins",
    commodity="large_cardamom",
    grade="bold",
    event_date=_E6_DATE,
    expected_direction="down",
    expected_magnitude="moderate",
    actual_movement_pct=-0.30,
    actual_days_to_move=365,
    horizon="2w",
    description=(
        "§1.5 documents 2018 Rs 850/kg (−68% from 2016 peak). Slow slide "
        "toward the mid-2022 Rs 700 trough. Q4 2018 date approximate."
    ),
    source_reference="aidlc-docs/inception/research/01-market-analysis.md §1.5",
    approximate=True,
    pre_event_context_facts=_E6_FACTS,
)

E7 = BacktestEvent(
    event_id="E7",
    name="Cardamom 2022-07 trough (Rs 700/kg)",
    commodity="large_cardamom",
    grade="bold",
    event_date=_E7_DATE,
    expected_direction="stable",
    expected_magnitude=None,
    actual_movement_pct=-0.03,
    actual_days_to_move=30,
    horizon="2w",
    description=(
        "Multi-year trough plateau. §1.5 explicitly cites mid-July 2022 "
        "Rs 700/kg. Rules should call 'stable' or possibly weak 'down'."
    ),
    source_reference="aidlc-docs/inception/research/01-market-analysis.md §1.5",
    pre_event_context_facts=_E7_FACTS,
)

E8 = BacktestEvent(
    event_id="E8",
    name="Cardamom 2025-Q1 export surge start",
    commodity="large_cardamom",
    grade="bold",
    event_date=_E8_DATE,
    expected_direction="up",
    expected_magnitude="sharp",
    actual_movement_pct=0.60,
    actual_days_to_move=90,
    horizon="2w",
    description=(
        "Ramadan-driven Indian re-export forward-buying kicks off the "
        "FY 2025/26 record run. §1.5 anchors Dec 2024 as the surge start; "
        "we mid-anchor at 2025-01-15."
    ),
    source_reference="aidlc-docs/inception/research/01-market-analysis.md §1.5",
    approximate=True,
    pre_event_context_facts=_E8_FACTS,
)

E9 = BacktestEvent(
    event_id="E9",
    name="Cardamom 2025-Q2 sustained surge",
    commodity="large_cardamom",
    grade="bold",
    event_date=_E9_DATE,
    expected_direction="up",
    expected_magnitude="moderate",
    actual_movement_pct=0.30,
    actual_days_to_move=90,
    horizon="2w",
    description=(
        "Continuation of Q1 surge; on trajectory to Dec 2025 Rs 2,600/kg "
        "(§1.5). Q2 anchor 2025-05-15 approximate."
    ),
    source_reference="aidlc-docs/inception/research/01-market-analysis.md §1.5",
    approximate=True,
    pre_event_context_facts=_E9_FACTS,
)


# --------------------------------------------------------------------------- #
# Scenarios                                                                    #
# --------------------------------------------------------------------------- #


HISTORICAL_SHOCKS_V1: BacktestScenario = BacktestScenario(
    scenario_id="historical_shocks_v1",
    name="Historical shocks v1 (ginger + cardamom, 2016-2025)",
    events=[E1, E2, E3, E4, E5, E6, E7, E8, E9],
    point_in_time_data_cutoff=date(2025, 12, 31),
    description=(
        "Nine hand-compiled shock events sourced from "
        "aidlc-docs/inception/research/01-market-analysis.md §§1.5, 2.5. "
        "Broom-grass slots (E10-E12) intentionally omitted — §3.5 documents "
        "NO verified single-shock events over the past 10 years. This is a "
        "genuine data-quality gap, not an oversight."
    ),
)


# A short 2-event scenario used by the smoke test.
SMOKE_SCENARIO: BacktestScenario = BacktestScenario(
    scenario_id="smoke_v1",
    name="Smoke test scenario (2 events)",
    events=[E7, E8],
    point_in_time_data_cutoff=date(2025, 12, 31),
    description="Two-event smoke test — used only by tests/test_backtest_smoke.py.",
)


SCENARIOS: dict[str, BacktestScenario] = {
    HISTORICAL_SHOCKS_V1.scenario_id: HISTORICAL_SHOCKS_V1,
    SMOKE_SCENARIO.scenario_id: SMOKE_SCENARIO,
}


__all__ = [
    "E1",
    "E2",
    "E3",
    "E4",
    "E5",
    "E6",
    "E7",
    "E8",
    "E9",
    "HISTORICAL_SHOCKS_V1",
    "SCENARIOS",
    "SMOKE_SCENARIO",
]
