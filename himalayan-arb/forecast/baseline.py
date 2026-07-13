"""Layer C — naive time-series baseline.

Provides an *unbiased* baseline for the rule engine to be reconciled against.
If Layer A and Layer C disagree, the engine downgrades confidence — this
is the honesty mechanism: rules are opinionated, naive-forecasts are not.

All functions are pure over an input DataFrame with columns matching the
``price_facts`` MVP-Zero contract.
"""

from __future__ import annotations

import math
from datetime import timedelta

import pandas as pd

from forecast.schemas import Direction, LayerCOutput

#: Layer-C model version tag.  Bump when the naive-forecast maths change.
LAYER_C_VERSION: str = "rules-v0.1"

#: Horizon → lag (days) used by :func:`seasonal_naive_forecast`.  A 1-week
#: forecast looks at the price 7 days ago; a 2-week forecast at 14 days.
HORIZON_LAG_DAYS: dict[str, int] = {"1w": 7, "2w": 14}

#: Direction band for the naive comparison: |Δ| < 1% → 'stable'.  This is
#: intentionally *tight* — the naive baseline should NOT emit strong signals;
#: any weak trend counts as a directional bet.
NAIVE_STABLE_BAND_PCT: float = 0.01


def _sorted_prices(df: pd.DataFrame) -> pd.DataFrame:
    """Return ``df`` sorted ascending by ``event_date`` with a fresh index."""
    out = df.sort_values("event_date").reset_index(drop=True)
    return out


def _location_groups(df: pd.DataFrame) -> list[pd.DataFrame]:
    """Split ``df`` into one group per market/location.

    Markets trade at persistently different price levels (Siliguri large
    cardamom runs ~25% above Singtam), so any latest-vs-reference comparison
    is only meaningful *within* a market.  A missing ``location`` column or
    NULL locations fall into a single group.
    """
    if "location" not in df.columns:
        return [df]
    return [g for _, g in df.groupby(df["location"].fillna(""), sort=False)]


def _majority_direction(directions: list[Direction]) -> Direction:
    """Majority vote across per-market directions; ties are ``'stable'``."""
    if not directions:
        return "stable"
    counts = {
        "up": directions.count("up"),
        "down": directions.count("down"),
        "stable": directions.count("stable"),
    }
    best = max(counts.values())
    winners = [d for d, c in counts.items() if c == best]
    return winners[0] if len(winners) == 1 else "stable"


def _moving_average(prices: pd.Series, window: int) -> float:
    """Trailing-``window`` mean of ``prices``, or NaN if too short."""
    if len(prices) < window:
        return float("nan")
    return float(prices.tail(window).mean())


def _classify_delta(latest: float, reference: float) -> Direction:
    """Return direction based on latest-vs-reference with a 1% deadband."""
    if reference == 0 or math.isnan(reference):
        return "stable"
    pct = (latest - reference) / reference
    if pct > NAIVE_STABLE_BAND_PCT:
        return "up"
    if pct < -NAIVE_STABLE_BAND_PCT:
        return "down"
    return "stable"


def naive_forecast(df: pd.DataFrame) -> Direction:
    """Persistence (random-walk) forecast: last price carries forward.

    Compares the last observed price to the *previous* observed price
    **within each market**, then majority-votes across markets — comparing
    the last two pooled rows would difference two different markets' price
    levels whenever multiple markets report on the same date.
    If no market has two observations, the direction is ``'stable'``.
    """
    if df.empty:
        return "stable"
    directions: list[Direction] = []
    for group in _location_groups(df):
        prices = _sorted_prices(group)["value_numeric"].astype(float)
        if len(prices) < 2:
            continue
        directions.append(
            _classify_delta(float(prices.iloc[-1]), float(prices.iloc[-2]))
        )
    return _majority_direction(directions)


def seasonal_naive_forecast(
    df: pd.DataFrame, horizon_days: int
) -> tuple[Direction, float | None]:
    """Seasonal-naive forecast: reference price is ``horizon_days`` ago.

    Returns ``(direction, reference_price)`` where ``reference_price`` is the
    fact whose ``event_date`` is closest to ``latest_date - horizon_days``.
    If no fact falls in the window, ``reference_price`` is ``None`` and
    direction defaults to ``'stable'``.
    """
    if df.empty:
        return "stable", None

    directions: list[Direction] = []
    references: list[float] = []
    for group in _location_groups(df):
        sorted_df = _sorted_prices(group)
        if len(sorted_df) < 2:
            continue
        latest_date = pd.to_datetime(sorted_df["event_date"].iloc[-1]).date()
        target = latest_date - timedelta(days=horizon_days)

        # Consider only facts strictly older than this market's latest row.
        older = sorted_df.iloc[:-1].copy()
        older["_edate"] = pd.to_datetime(older["event_date"]).dt.date
        # Nearest fact to ``target`` (ties broken by newer).
        older["_dist"] = older["_edate"].apply(lambda d: abs((d - target).days))
        older.sort_values(["_dist", "_edate"], ascending=[True, False], inplace=True)
        reference_price = float(older["value_numeric"].iloc[0])
        latest_price = float(sorted_df["value_numeric"].iloc[-1])
        directions.append(_classify_delta(latest_price, reference_price))
        references.append(reference_price)

    if not directions:
        return "stable", None
    # Median reference across markets — narrative only; direction comes from
    # the per-market vote, never from cross-market price levels.
    median_ref = float(pd.Series(references).median())
    return _majority_direction(directions), median_ref


def run_layer_c(
    df: pd.DataFrame,
    commodity: str,
    grade: str,
    horizon: str,
) -> LayerCOutput:
    """Run the naive baselines and return a :class:`LayerCOutput` snapshot.

    Filters ``df`` to ``(commodity, grade)``, then computes:

    * :func:`naive_forecast`
    * :func:`seasonal_naive_forecast` at the horizon-appropriate lag
      (7 days for ``'1w'``, 14 days for ``'2w'``)
    * MA7 and MA14 for cross-layer sanity checks
    """
    filtered = df[(df["commodity"] == commodity) & (df["grade"] == grade)]
    sorted_df = _sorted_prices(filtered)

    # Cross-market medians of per-market stats — reporting/sanity fields
    # only; directions below come from per-market comparisons.
    per_latest: list[float] = []
    per_ma7: list[float] = []
    per_ma14: list[float] = []
    for group in _location_groups(sorted_df):
        prices = _sorted_prices(group)["value_numeric"].astype(float)
        if not len(prices):
            continue
        per_latest.append(float(prices.iloc[-1]))
        per_ma7.append(_moving_average(prices, 7))
        per_ma14.append(_moving_average(prices, 14))

    def _median(values: list[float]) -> float:
        clean = [v for v in values if not math.isnan(v)]
        return float(pd.Series(clean).median()) if clean else float("nan")

    latest_price = _median(per_latest)
    ma7 = _median(per_ma7)
    ma14 = _median(per_ma14)

    lag_days = HORIZON_LAG_DAYS.get(horizon, 7)
    naive_dir = naive_forecast(sorted_df)
    seasonal_dir, seasonal_ref = seasonal_naive_forecast(sorted_df, lag_days)

    return LayerCOutput(
        naive_direction=naive_dir,
        seasonal_naive_direction=seasonal_dir,
        latest_price=latest_price,
        ma7=ma7,
        ma14=ma14,
        seasonal_reference_price=seasonal_ref,
        seasonal_lag_days=lag_days,
    )


__all__ = [
    "HORIZON_LAG_DAYS",
    "LAYER_C_VERSION",
    "NAIVE_STABLE_BAND_PCT",
    "naive_forecast",
    "run_layer_c",
    "seasonal_naive_forecast",
]
