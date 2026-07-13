"""Layer A — deterministic rule engine for the MVP-Zero forecast.

Everything in this module is a **pure function** of the input DataFrame and
the rule-configuration constants below.  No I/O, no clocks, no globals mutated.

Rule taxonomy (each rule = one function):

* :func:`rule_momentum_7d` — short-horizon trend around the 7-day MA.
* :func:`rule_momentum_14d` — medium-horizon trend around the 14-day MA.
* :func:`rule_tier1_freshness` — detects stale Tier-1 signals per commodity.
* :func:`rule_sparse_data` — refuses to forecast when the sample is too small.
* :func:`rule_magnitude_band` — maps signed % deviation to slight/moderate/sharp.
* :func:`rule_tier_weighted_confidence` — turns fact count + source tiers into
  a low/medium/high confidence.

Aggregation is done by :func:`run_layer_a`, which applies rules in a fixed
order and short-circuits on ``RULE_SPARSE_DATA``.
"""

from __future__ import annotations

import math
import statistics
from datetime import date, datetime, timedelta, timezone
from typing import Any

import pandas as pd

from forecast.schemas import (
    Confidence,
    Direction,
    LayerAOutput,
    MagnitudeBand,
    RuleSignal,
)

# --------------------------------------------------------------------------- #
# Named constants — every threshold, window, and knob lives here.              #
# Rationale is documented inline; NEVER embed magic numbers in function bodies.#
# --------------------------------------------------------------------------- #

#: Layer-A model version tag.  Bump whenever any threshold or rule changes.
LAYER_A_VERSION: str = "rules-v0.1"

# ---- Momentum bands ------------------------------------------------------- #

#: 7-day momentum trigger: latest > MA7 * (1 + BAND_7D) → 'up',
#: latest < MA7 * (1 - BAND_7D) → 'down', else 'stable'.
#: 3% chosen because typical daily cardamom auction noise at Singtam/Gangtok
#: sits around ±1-2% around the 7-day MA in the fixture history (Ref 04-§1.2).
MOMENTUM_7D_BAND_PCT: float = 0.03

#: 14-day momentum trigger, same shape but wider band (medium-horizon signal
#: needs a stronger move to overcome the smoothing).
MOMENTUM_14D_BAND_PCT: float = 0.05

# ---- Magnitude bands ------------------------------------------------------ #

#: |dev|/MA thresholds mapping % deviation from MA to a qualitative band.
#: <3% → slight, 3-7% → moderate, >7% → sharp.  Chosen to match FR-FCST-*
#: "banded not point" philosophy (Ref 04-§1.2).
MAGNITUDE_SLIGHT_MAX_PCT: float = 0.03
MAGNITUDE_MODERATE_MAX_PCT: float = 0.07

# ---- Data-sufficiency ----------------------------------------------------- #

#: Rolling window for "trailing history" checks.
TRAILING_HISTORY_DAYS: int = 21

#: Min facts in ``TRAILING_HISTORY_DAYS`` required to produce ANY directional
#: signal.  Below this we emit ``insufficient_signal`` — this is the
#: honesty valve (Ref 04-§1.2 FLAT clause taken further).
MIN_FACTS_FOR_SIGNAL: int = 5

# ---- Tier-1 freshness ----------------------------------------------------- #

#: Per-commodity staleness windows on Tier-1 signals (FR-FCST-9).
#: Cardamom and ginger are daily/near-daily crops; broom grass is annual-ish.
FRESHNESS_WINDOW_DAYS: dict[str, int] = {
    "cardamom": 7,
    "large_cardamom": 7,
    "ginger": 7,
    "broom_grass": 21,
    "amriso": 21,
}

#: Default freshness window (days) when the commodity is not in the map above.
DEFAULT_FRESHNESS_WINDOW_DAYS: int = 7

# ---- Confidence weighting ------------------------------------------------- #

#: Fact count at which the count-multiplier saturates (>= this many facts →
#: full weight).  Below this the confidence is proportionally attenuated.
CONFIDENCE_COUNT_SATURATION: int = 10

#: base_score < LOW → 'low'; base_score < MED → 'medium'; else 'high'.
CONFIDENCE_LOW_MAX: float = 0.30
CONFIDENCE_MED_MAX: float = 0.60

# --------------------------------------------------------------------------- #
# Individual rule functions                                                    #
# --------------------------------------------------------------------------- #


def _moving_average(prices: pd.Series, window: int) -> float:
    """Return the mean of the trailing ``window`` prices, or NaN if too short.

    ``prices`` must already be sorted ascending by event date.
    """
    if len(prices) < window:
        return float("nan")
    tail = prices.tail(window)
    return float(tail.mean())


def rule_momentum_7d(latest_price: float, ma7: float) -> tuple[RuleSignal, float]:
    """Short-horizon momentum rule.

    Compares ``latest_price`` to the 7-day moving average using a symmetric
    band of :data:`MOMENTUM_7D_BAND_PCT`:

    * ``latest > ma7 * (1 + band)`` → ``'up'``
    * ``latest < ma7 * (1 - band)`` → ``'down'``
    * otherwise                        → ``'stable'``

    Returns the signal plus the signed % deviation ``(latest - ma7) / ma7``.
    If ``ma7`` is NaN (insufficient history), returns ``('stable', NaN)``.
    """
    if math.isnan(ma7) or ma7 == 0.0:
        return "stable", float("nan")
    dev = (latest_price - ma7) / ma7
    if dev > MOMENTUM_7D_BAND_PCT:
        return "up", dev
    if dev < -MOMENTUM_7D_BAND_PCT:
        return "down", dev
    return "stable", dev


def rule_momentum_14d(latest_price: float, ma14: float) -> tuple[RuleSignal, float]:
    """Medium-horizon momentum rule.

    Identical shape to :func:`rule_momentum_7d` but uses the 14-day MA and a
    wider band of :data:`MOMENTUM_14D_BAND_PCT`.
    """
    if math.isnan(ma14) or ma14 == 0.0:
        return "stable", float("nan")
    dev = (latest_price - ma14) / ma14
    if dev > MOMENTUM_14D_BAND_PCT:
        return "up", dev
    if dev < -MOMENTUM_14D_BAND_PCT:
        return "down", dev
    return "stable", dev


def rule_tier1_freshness(
    df: pd.DataFrame, commodity: str, now: datetime
) -> tuple[bool, int | None]:
    """Tier-1 staleness rule (FR-FCST-9).

    Given the (already-filtered) DataFrame, return ``(is_stale, age_days)``
    where ``is_stale`` is True iff the most recent Tier-1 fact
    (``source_tier == 1``) is older than the per-commodity threshold in
    :data:`FRESHNESS_WINDOW_DAYS`.  If there are no Tier-1 facts at all,
    ``is_stale`` is True and ``age_days`` is ``None``.
    """
    threshold = FRESHNESS_WINDOW_DAYS.get(commodity, DEFAULT_FRESHNESS_WINDOW_DAYS)
    tier1 = df[df["source_tier"] == 1]
    if tier1.empty:
        return True, None
    latest_tier1_date = pd.to_datetime(tier1["event_date"]).max().date()
    today = now.date() if isinstance(now, datetime) else now
    age_days = (today - latest_tier1_date).days
    return age_days > threshold, age_days


def rule_sparse_data(df: pd.DataFrame, now: datetime) -> tuple[bool, int]:
    """Sparse-data guard.

    Returns ``(is_sparse, count)`` where ``count`` is the number of facts in
    the trailing :data:`TRAILING_HISTORY_DAYS` days.  ``is_sparse`` is True
    when ``count < MIN_FACTS_FOR_SIGNAL``.  Callers MUST short-circuit and
    emit ``'insufficient_signal'`` when this fires.
    """
    today = now.date() if isinstance(now, datetime) else now
    cutoff = today - timedelta(days=TRAILING_HISTORY_DAYS)
    trailing = df[pd.to_datetime(df["event_date"]).dt.date >= cutoff]
    count = int(len(trailing))
    return count < MIN_FACTS_FOR_SIGNAL, count


def rule_magnitude_band(direction: Direction, momentum_pct: float) -> MagnitudeBand | None:
    """Map a signed % deviation to a qualitative magnitude band.

    * ``direction == 'stable'`` or ``'insufficient_signal'`` → ``None``
    * ``|momentum_pct| < 3%``                                 → ``'slight'``
    * ``3% <= |momentum_pct| <= 7%``                          → ``'moderate'``
    * ``|momentum_pct| > 7%``                                 → ``'sharp'``

    NaN momentum is treated as no band (``None``) since we cannot classify it.
    """
    if direction in ("stable", "insufficient_signal"):
        return None
    if math.isnan(momentum_pct):
        return None
    abs_pct = abs(momentum_pct)
    if abs_pct < MAGNITUDE_SLIGHT_MAX_PCT:
        return "slight"
    if abs_pct <= MAGNITUDE_MODERATE_MAX_PCT:
        return "moderate"
    return "sharp"


def rule_tier_weighted_confidence(
    fact_tiers: list[int],
) -> tuple[Confidence, float]:
    """Confidence from tier-weighted count.

    ``weighted_tier   = sum(1/tier for tier in fact_tiers) / count``
    ``base_score      = weighted_tier * min(count / SATURATION, 1.0)``

    Then::

        base_score  < CONFIDENCE_LOW_MAX      → 'low'
        base_score  < CONFIDENCE_MED_MAX      → 'medium'
        otherwise                             → 'high'

    Empty ``fact_tiers`` → ``('low', 0.0)``.  Any non-positive tier is
    treated as tier 5 (worst) rather than crashing on ``1/0``.
    """
    if not fact_tiers:
        return "low", 0.0
    safe_tiers = [t if t and t > 0 else 5 for t in fact_tiers]
    count = len(safe_tiers)
    weighted_tier = sum(1.0 / t for t in safe_tiers) / count
    count_multiplier = min(count / CONFIDENCE_COUNT_SATURATION, 1.0)
    base_score = weighted_tier * count_multiplier
    if base_score < CONFIDENCE_LOW_MAX:
        return "low", base_score
    if base_score < CONFIDENCE_MED_MAX:
        return "medium", base_score
    return "high", base_score


# --------------------------------------------------------------------------- #
# Aggregation                                                                  #
# --------------------------------------------------------------------------- #


def _reconcile_momentum(
    signal_7d: RuleSignal, signal_14d: RuleSignal
) -> Direction:
    """Combine 7d and 14d momentum signals into one direction.

    Preference order (deterministic, no ambiguity):

    * If they agree, return that signal.
    * If either says a directional move (up/down) and the other is stable,
      trust the shorter horizon (7d dominates 14d).  This matches trader
      intuition: 7d is fresher, 14d is confirmation.
    * If they disagree on direction (7d up vs 14d down or vice versa),
      return ``'stable'`` — reject the trade.
    """
    if signal_7d == signal_14d:
        return signal_7d
    if signal_7d == "stable":
        return signal_14d
    if signal_14d == "stable":
        return signal_7d
    return "stable"  # outright disagreement → refuse to call


def run_layer_a(
    df: pd.DataFrame,
    commodity: str,
    grade: str,
    horizon: str,
    now: datetime | None = None,
) -> LayerAOutput:
    """Run every Layer-A rule and return an aggregated :class:`LayerAOutput`.

    Steps (order matters):

    1. Filter ``df`` to the requested ``(commodity, grade)`` and sort by
       ``event_date`` ascending.
    2. Short-circuit on :func:`rule_sparse_data` → ``insufficient_signal``.
    3. Compute MA7, MA14, latest price.
    4. Fire :func:`rule_momentum_7d` and :func:`rule_momentum_14d`.
    5. Reconcile them into a final :data:`Direction`.
    6. Compute :func:`rule_magnitude_band` and :func:`rule_tier1_freshness`.
    7. Compute :func:`rule_tier_weighted_confidence` from the filtered facts.

    ``horizon`` is accepted for future use (band widening for 2w) but is not
    yet a threshold input at MVP-Zero.
    """
    if now is None:
        now = datetime.now(timezone.utc)

    filtered = df[(df["commodity"] == commodity) & (df["grade"] == grade)].copy()
    filtered.sort_values("event_date", inplace=True)
    filtered.reset_index(drop=True, inplace=True)

    rules_fired: list[str] = []

    # ---- 1. Sparse-data guard -------------------------------------------- #
    is_sparse, count_trailing = rule_sparse_data(filtered, now)
    if is_sparse:
        rules_fired.append("RULE_SPARSE_DATA")
        stale, age_days = rule_tier1_freshness(filtered, commodity, now)
        return LayerAOutput(
            rules_fired=rules_fired,
            direction="insufficient_signal",
            magnitude_band=None,
            fact_count_trailing_21d=count_trailing,
            staleness_flag=stale,
            days_since_latest_tier1_fact=age_days,
        )

    # ---- 2. Prices, MAs (per market, aggregated by median) --------------- #
    # Markets trade at persistently different levels (Siliguri runs ~25%
    # above Singtam), so latest-vs-MA is only meaningful within one market.
    # We compute the momentum deviation per market and take the median; the
    # reported latest/MA fields are cross-market medians for the narrative.
    if "location" in filtered.columns:
        groups = [
            g for _, g in filtered.groupby(filtered["location"].fillna(""), sort=False)
        ]
    else:
        groups = [filtered]

    per_latest: list[float] = []
    per_ma7: list[float] = []
    per_ma14: list[float] = []
    devs_7d: list[float] = []
    devs_14d: list[float] = []
    for group in groups:
        prices = (
            group.sort_values("event_date")["value_numeric"]
            .astype(float)
            .reset_index(drop=True)
        )
        if not len(prices):
            continue
        loc_latest = float(prices.iloc[-1])
        loc_ma7 = _moving_average(prices, 7)
        loc_ma14 = _moving_average(prices, 14)
        per_latest.append(loc_latest)
        per_ma7.append(loc_ma7)
        per_ma14.append(loc_ma14)
        if not math.isnan(loc_ma7) and loc_ma7 != 0.0:
            devs_7d.append((loc_latest - loc_ma7) / loc_ma7)
        if not math.isnan(loc_ma14) and loc_ma14 != 0.0:
            devs_14d.append((loc_latest - loc_ma14) / loc_ma14)

    def _median(values: list[float]) -> float:
        clean = [v for v in values if not math.isnan(v)]
        return statistics.median(clean) if clean else float("nan")

    latest_price = _median(per_latest)
    ma7 = _median(per_ma7)
    ma14 = _median(per_ma14)
    dev_7d_median = _median(devs_7d)
    dev_14d_median = _median(devs_14d)

    # ---- 3. Momentum rules ----------------------------------------------- #
    # Feeding (1 + dev, 1.0) reuses the band thresholds inside the rule
    # functions verbatim while signalling off the median per-market deviation.
    signal_7d, dev_7d = rule_momentum_7d(1.0 + dev_7d_median, 1.0)
    signal_14d, dev_14d = rule_momentum_14d(1.0 + dev_14d_median, 1.0)
    rules_fired.append(f"RULE_MOMENTUM_7D:{signal_7d}")
    rules_fired.append(f"RULE_MOMENTUM_14D:{signal_14d}")
    direction: Direction = _reconcile_momentum(signal_7d, signal_14d)

    # ---- 4. Magnitude band ---------------------------------------------- #
    # Prefer 7d deviation for banding; fall back to 14d if 7d is NaN.
    banding_dev = dev_7d if not math.isnan(dev_7d) else dev_14d
    magnitude_band = rule_magnitude_band(direction, banding_dev)
    if magnitude_band is not None:
        rules_fired.append(f"RULE_MAGNITUDE_BAND:{magnitude_band}")

    # ---- 5. Freshness --------------------------------------------------- #
    stale, age_days = rule_tier1_freshness(filtered, commodity, now)
    if stale:
        rules_fired.append("RULE_TIER1_FRESHNESS:stale")

    # ---- 6. Tier-weighted confidence ------------------------------------ #
    fact_tiers = [int(t) for t in filtered["source_tier"].tolist()]
    tier_conf, base_score = rule_tier_weighted_confidence(fact_tiers)
    rules_fired.append(f"RULE_TIER_WEIGHTED_CONFIDENCE:{tier_conf}")

    # Ratio forms of the median per-market deviations (NOT median-latest over
    # median-MA, which could mix markets again).
    price_vs_ma7 = 1.0 + dev_7d if not math.isnan(dev_7d) else float("nan")
    price_vs_ma14 = 1.0 + dev_14d if not math.isnan(dev_14d) else float("nan")

    return LayerAOutput(
        rules_fired=rules_fired,
        direction=direction,
        magnitude_band=magnitude_band,
        latest_price=latest_price,
        ma7=ma7,
        ma14=ma14,
        momentum_7d=dev_7d,
        momentum_14d=dev_14d,
        price_vs_ma7=price_vs_ma7,
        price_vs_ma14=price_vs_ma14,
        fact_count_trailing_21d=count_trailing,
        weighted_tier_score=base_score,
        tier_confidence=tier_conf,
        staleness_flag=stale,
        days_since_latest_tier1_fact=age_days,
    )


__all__ = [
    "CONFIDENCE_COUNT_SATURATION",
    "CONFIDENCE_LOW_MAX",
    "CONFIDENCE_MED_MAX",
    "DEFAULT_FRESHNESS_WINDOW_DAYS",
    "FRESHNESS_WINDOW_DAYS",
    "LAYER_A_VERSION",
    "MAGNITUDE_MODERATE_MAX_PCT",
    "MAGNITUDE_SLIGHT_MAX_PCT",
    "MIN_FACTS_FOR_SIGNAL",
    "MOMENTUM_14D_BAND_PCT",
    "MOMENTUM_7D_BAND_PCT",
    "TRAILING_HISTORY_DAYS",
    "rule_magnitude_band",
    "rule_momentum_14d",
    "rule_momentum_7d",
    "rule_sparse_data",
    "rule_tier1_freshness",
    "rule_tier_weighted_confidence",
    "run_layer_a",
]
