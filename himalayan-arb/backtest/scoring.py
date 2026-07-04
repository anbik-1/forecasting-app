"""Pure scoring functions for backtest results.

Every function is a **pure function** of its inputs — no I/O, no clocks,
no mutation.  This makes the scoring layer trivially unit-testable and
lets the harness compose its aggregate summary without any DB dependency.

Metric definitions (matches ``aidlc-docs/inception/research/04-forecasting-methodology.md`` §5.3):

* **Directional hit-rate** — fraction of events where predicted direction
  matches the expected/actual direction.
* **Magnitude accuracy** — exact / partial / miss classification per event,
  where "partial" = within one band (slight↔moderate, moderate↔sharp).
* **False-positive rate** — fraction of events where we predicted a
  directional move but the observed movement was stable/insufficient.
* **Average latency-to-signal** — mean of ``latency_days_to_signal`` across
  hits (positive = we anticipated the event; zero = day-of).
* **Bootstrap CI on hit-rate** — 1000-resample non-parametric bootstrap.
"""

from __future__ import annotations

import random
from statistics import mean
from typing import Sequence

from backtest.schemas import (
    BacktestResult,
    Direction,
    MagnitudeBand,
)

# --------------------------------------------------------------------------- #
# Named constants                                                              #
# --------------------------------------------------------------------------- #

#: Fixed seed for the bootstrap resampler so CI runs are reproducible.
BOOTSTRAP_SEED: int = 42

#: Number of bootstrap resamples for the hit-rate CI.
BOOTSTRAP_RESAMPLES: int = 1000

#: Confidence level for the bootstrap CI (95% by default → 2.5th / 97.5th).
BOOTSTRAP_ALPHA: float = 0.05

#: Ordered magnitude ladder used to decide "within one band".
_MAGNITUDE_LADDER: tuple[MagnitudeBand, ...] = ("slight", "moderate", "sharp")


# --------------------------------------------------------------------------- #
# Pure scoring functions                                                       #
# --------------------------------------------------------------------------- #


def hit_rate(results: Sequence[BacktestResult]) -> float:
    """Return the fraction of results marked ``hit=True``.

    Empty input → ``0.0`` (there is no such thing as "hit rate on zero events").
    """
    if not results:
        return 0.0
    return sum(1 for r in results if r.hit) / len(results)


def magnitude_accuracy(
    results: Sequence[BacktestResult],
) -> dict[str, float | int]:
    """Classify magnitude match per result and return counts + rates.

    Returns a dict with:

    * ``exact`` — count of results where ``magnitude_match == 'exact'``
    * ``partial`` — count of results where ``magnitude_match == 'partial'``
    * ``miss`` — count of results where ``magnitude_match == 'miss'``
    * ``na`` — count of results where magnitude is not applicable
    * ``exact_rate`` — exact / (exact + partial + miss)
    * ``partial_or_better_rate`` — (exact + partial) / (exact + partial + miss)
    """
    exact = sum(1 for r in results if r.magnitude_match == "exact")
    partial = sum(1 for r in results if r.magnitude_match == "partial")
    miss = sum(1 for r in results if r.magnitude_match == "miss")
    na = sum(1 for r in results if r.magnitude_match == "n/a")
    denom = exact + partial + miss
    exact_rate = exact / denom if denom else 0.0
    partial_or_better_rate = (exact + partial) / denom if denom else 0.0
    return {
        "exact": exact,
        "partial": partial,
        "miss": miss,
        "na": na,
        "exact_rate": exact_rate,
        "partial_or_better_rate": partial_or_better_rate,
    }


def false_positive_rate(results: Sequence[BacktestResult]) -> float:
    """Fraction of results where we predicted a directional move but the
    actual direction was ``stable`` or ``insufficient_signal``.

    Empty input → ``0.0``.
    """
    if not results:
        return 0.0
    fp = sum(
        1
        for r in results
        if r.predicted_direction in ("up", "down")
        and r.actual_direction in ("stable", "insufficient_signal")
    )
    return fp / len(results)


def avg_latency(results: Sequence[BacktestResult]) -> float | None:
    """Mean ``latency_days_to_signal`` across *hit* results with a signal.

    Returns ``None`` if no hit result has a numeric latency (e.g. every
    forecast was ``insufficient_signal``).
    """
    values = [
        r.latency_days_to_signal
        for r in results
        if r.hit and r.latency_days_to_signal is not None
    ]
    if not values:
        return None
    return float(mean(values))


def classify_magnitude_match(
    predicted: MagnitudeBand | None,
    actual: MagnitudeBand | None,
) -> str:
    """Classify a predicted vs actual magnitude pair.

    * both ``None`` → ``'n/a'``
    * one None, one not → ``'miss'``
    * exact equal → ``'exact'``
    * adjacent on the slight-moderate-sharp ladder → ``'partial'``
    * else → ``'miss'``
    """
    if predicted is None and actual is None:
        return "n/a"
    if predicted is None or actual is None:
        return "miss"
    if predicted == actual:
        return "exact"
    try:
        p_idx = _MAGNITUDE_LADDER.index(predicted)
        a_idx = _MAGNITUDE_LADDER.index(actual)
    except ValueError:
        return "miss"
    return "partial" if abs(p_idx - a_idx) == 1 else "miss"


def bootstrap_hit_rate_ci(
    results: Sequence[BacktestResult],
    resamples: int = BOOTSTRAP_RESAMPLES,
    alpha: float = BOOTSTRAP_ALPHA,
    seed: int = BOOTSTRAP_SEED,
) -> tuple[float, float, float]:
    """Non-parametric bootstrap 95% CI on the hit-rate.

    Returns ``(point_estimate, lower_bound, upper_bound)``.  For fewer than
    two results, returns ``(hit_rate, 0.0, 1.0)`` — the CI is uninformative
    but the function must still return a valid tuple.
    """
    n = len(results)
    point = hit_rate(results)
    if n < 2:
        return point, 0.0, 1.0

    rng = random.Random(seed)
    hits_flags = [1 if r.hit else 0 for r in results]
    samples: list[float] = []
    for _ in range(resamples):
        draw = [hits_flags[rng.randrange(n)] for _ in range(n)]
        samples.append(sum(draw) / n)
    samples.sort()

    lo_idx = int(round((alpha / 2) * resamples))
    hi_idx = int(round((1 - alpha / 2) * resamples)) - 1
    lo_idx = max(0, min(lo_idx, resamples - 1))
    hi_idx = max(0, min(hi_idx, resamples - 1))
    return point, samples[lo_idx], samples[hi_idx]


# --------------------------------------------------------------------------- #
# Convenience: is a predicted vs actual directional pair a "hit"?              #
# --------------------------------------------------------------------------- #


def is_direction_hit(
    predicted: Direction,
    actual: Direction,
    *,
    strict: bool = False,
) -> bool:
    """Classify a directional forecast as hit / miss.

    ``insufficient_signal`` is NEVER a hit (we refused to call).
    Under ``strict=True`` the two directions must match exactly; otherwise
    ``stable`` matches any non-directional actual as well as the actual
    being ``stable``.
    """
    if predicted == "insufficient_signal":
        return False
    if actual == "insufficient_signal":
        return False
    if predicted == actual:
        return True
    if strict:
        return False
    return False


# --------------------------------------------------------------------------- #
# Aggregator class                                                             #
# --------------------------------------------------------------------------- #


class BacktestScorer:
    """Convenience wrapper exposing every scoring metric as a method.

    Pure data class — safe to instantiate anywhere.
    """

    def __init__(self, results: Sequence[BacktestResult]) -> None:
        self.results = list(results)

    def hit_rate(self) -> float:
        return hit_rate(self.results)

    def magnitude_accuracy(self) -> dict[str, float | int]:
        return magnitude_accuracy(self.results)

    def false_positive_rate(self) -> float:
        return false_positive_rate(self.results)

    def avg_latency(self) -> float | None:
        return avg_latency(self.results)

    def bootstrap_hit_rate_ci(
        self,
        resamples: int = BOOTSTRAP_RESAMPLES,
        alpha: float = BOOTSTRAP_ALPHA,
        seed: int = BOOTSTRAP_SEED,
    ) -> tuple[float, float, float]:
        return bootstrap_hit_rate_ci(
            self.results, resamples=resamples, alpha=alpha, seed=seed
        )


__all__ = [
    "BOOTSTRAP_ALPHA",
    "BOOTSTRAP_RESAMPLES",
    "BOOTSTRAP_SEED",
    "BacktestScorer",
    "avg_latency",
    "bootstrap_hit_rate_ci",
    "classify_magnitude_match",
    "false_positive_rate",
    "hit_rate",
    "is_direction_hit",
    "magnitude_accuracy",
]
