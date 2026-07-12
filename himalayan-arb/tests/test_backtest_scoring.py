"""Unit tests for :mod:`backtest.scoring`.

Everything under test here is a pure function of the inputs.  No DB, no
network, no clocks.
"""

from __future__ import annotations

from backtest.schemas import BacktestResult
from backtest.scoring import (
    BacktestScorer,
    avg_latency,
    bootstrap_hit_rate_ci,
    classify_magnitude_match,
    false_positive_rate,
    hit_rate,
    magnitude_accuracy,
)


def _mkres(
    event_id: str,
    predicted: str,
    actual: str,
    *,
    hit: bool,
    predicted_magnitude: str | None = None,
    actual_magnitude: str | None = None,
    magnitude_match: str = "n/a",
    confidence: str = "medium",
    staleness: bool = False,
    latency: float | None = 3.0,
) -> BacktestResult:
    return BacktestResult(
        event_id=event_id,
        predicted_direction=predicted,  # type: ignore[arg-type]
        predicted_magnitude=predicted_magnitude,  # type: ignore[arg-type]
        actual_direction=actual,  # type: ignore[arg-type]
        actual_magnitude=actual_magnitude,  # type: ignore[arg-type]
        hit=hit,
        magnitude_match=magnitude_match,  # type: ignore[arg-type]
        confidence_predicted=confidence,  # type: ignore[arg-type]
        staleness_predicted=staleness,
        latency_days_to_signal=latency,
        reasoning="",
    )


# --------------------------------------------------------------------------- #
# hit_rate                                                                     #
# --------------------------------------------------------------------------- #


def test_hit_rate_all_correct() -> None:
    results = [
        _mkres("E1", "up", "up", hit=True),
        _mkres("E2", "down", "down", hit=True),
        _mkres("E3", "stable", "stable", hit=True),
    ]
    assert hit_rate(results) == 1.0


def test_hit_rate_none_correct() -> None:
    results = [
        _mkres("E1", "up", "down", hit=False),
        _mkres("E2", "down", "up", hit=False),
        _mkres("E3", "insufficient_signal", "up", hit=False),
    ]
    assert hit_rate(results) == 0.0


def test_hit_rate_partial() -> None:
    results = [
        _mkres("E1", "up", "up", hit=True),
        _mkres("E2", "up", "down", hit=False),
        _mkres("E3", "down", "down", hit=True),
        _mkres("E4", "insufficient_signal", "stable", hit=False),
    ]
    # 2 / 4 = 0.5
    assert hit_rate(results) == 0.5


def test_hit_rate_empty_returns_zero() -> None:
    assert hit_rate([]) == 0.0


# --------------------------------------------------------------------------- #
# magnitude_accuracy                                                            #
# --------------------------------------------------------------------------- #


def test_magnitude_accuracy_exact() -> None:
    results = [
        _mkres(
            "E1",
            "up",
            "up",
            hit=True,
            predicted_magnitude="sharp",
            actual_magnitude="sharp",
            magnitude_match="exact",
        ),
        _mkres(
            "E2",
            "down",
            "down",
            hit=True,
            predicted_magnitude="moderate",
            actual_magnitude="moderate",
            magnitude_match="exact",
        ),
    ]
    out = magnitude_accuracy(results)
    assert out["exact"] == 2
    assert out["partial"] == 0
    assert out["miss"] == 0
    assert out["exact_rate"] == 1.0
    assert out["partial_or_better_rate"] == 1.0


def test_magnitude_accuracy_partial() -> None:
    results = [
        _mkres(
            "E1",
            "up",
            "up",
            hit=True,
            predicted_magnitude="moderate",
            actual_magnitude="sharp",
            magnitude_match="partial",
        ),
        _mkres(
            "E2",
            "up",
            "up",
            hit=True,
            predicted_magnitude="slight",
            actual_magnitude="sharp",
            magnitude_match="miss",
        ),
        _mkres(
            "E3",
            "down",
            "down",
            hit=True,
            predicted_magnitude="sharp",
            actual_magnitude="sharp",
            magnitude_match="exact",
        ),
    ]
    out = magnitude_accuracy(results)
    assert out["exact"] == 1
    assert out["partial"] == 1
    assert out["miss"] == 1
    # exact_rate = 1/3
    assert abs(out["exact_rate"] - 1 / 3) < 1e-9
    # exact + partial = 2/3
    assert abs(out["partial_or_better_rate"] - 2 / 3) < 1e-9


def test_classify_magnitude_match_all_paths() -> None:
    assert classify_magnitude_match(None, None) == "n/a"
    assert classify_magnitude_match("sharp", None) == "miss"
    assert classify_magnitude_match(None, "sharp") == "miss"
    assert classify_magnitude_match("sharp", "sharp") == "exact"
    assert classify_magnitude_match("slight", "moderate") == "partial"
    assert classify_magnitude_match("moderate", "sharp") == "partial"
    assert classify_magnitude_match("slight", "sharp") == "miss"


# --------------------------------------------------------------------------- #
# false_positive_rate                                                           #
# --------------------------------------------------------------------------- #


def test_false_positive_rate() -> None:
    results = [
        # Genuine hit — not an FP.
        _mkres("E1", "up", "up", hit=True),
        # Predicted direction, but actual was stable → FP.
        _mkres("E2", "up", "stable", hit=False),
        # Predicted stable → NOT an FP by definition.
        _mkres("E3", "stable", "up", hit=False),
        # Predicted down, actual insufficient_signal → treated as FP.
        _mkres("E4", "down", "insufficient_signal", hit=False),
        # Miss but not an FP (different direction).
        _mkres("E5", "up", "down", hit=False),
    ]
    # 2 FPs out of 5 = 0.4
    assert false_positive_rate(results) == 0.4


def test_false_positive_rate_empty_returns_zero() -> None:
    assert false_positive_rate([]) == 0.0


# --------------------------------------------------------------------------- #
# avg_latency                                                                   #
# --------------------------------------------------------------------------- #


def test_avg_latency_across_hits() -> None:
    results = [
        _mkres("E1", "up", "up", hit=True, latency=3.0),
        _mkres("E2", "down", "down", hit=True, latency=5.0),
        _mkres("E3", "up", "down", hit=False, latency=2.0),  # miss — excluded
    ]
    assert avg_latency(results) == 4.0


def test_avg_latency_no_hits_returns_none() -> None:
    results = [
        _mkres("E1", "up", "down", hit=False, latency=3.0),
    ]
    assert avg_latency(results) is None


# --------------------------------------------------------------------------- #
# bootstrap CI                                                                  #
# --------------------------------------------------------------------------- #


def test_bootstrap_ci_returns_reasonable_range() -> None:
    # 10 events, 6 hits → point = 0.6.  95% CI should straddle 0.6.
    results = [_mkres(f"E{i}", "up", "up", hit=True) for i in range(6)] + [
        _mkres(f"E{i}", "up", "down", hit=False) for i in range(6, 10)
    ]
    point, lo, hi = bootstrap_hit_rate_ci(results, resamples=1000, seed=42)
    assert point == 0.6
    assert 0.0 <= lo <= point <= hi <= 1.0
    # For n=10 the 95% CI is wide but should span at most the full range.
    assert (hi - lo) > 0.0
    assert (hi - lo) <= 1.0


def test_bootstrap_ci_single_sample_returns_wide_ci() -> None:
    results = [_mkres("E1", "up", "up", hit=True)]
    point, lo, hi = bootstrap_hit_rate_ci(results)
    assert point == 1.0
    assert lo == 0.0
    assert hi == 1.0


# --------------------------------------------------------------------------- #
# BacktestScorer                                                                #
# --------------------------------------------------------------------------- #


def test_scorer_wraps_functions() -> None:
    results = [
        _mkres(
            "E1",
            "up",
            "up",
            hit=True,
            predicted_magnitude="moderate",
            actual_magnitude="moderate",
            magnitude_match="exact",
            latency=2.0,
        ),
        _mkres(
            "E2",
            "up",
            "stable",
            hit=False,
            predicted_magnitude="slight",
            actual_magnitude=None,
            magnitude_match="miss",
            latency=1.0,
        ),
    ]
    scorer = BacktestScorer(results)
    assert scorer.hit_rate() == 0.5
    mag = scorer.magnitude_accuracy()
    assert mag["exact"] == 1
    assert scorer.false_positive_rate() == 0.5
    assert scorer.avg_latency() == 2.0
    point, lo, hi = scorer.bootstrap_hit_rate_ci(resamples=200, seed=1)
    assert 0.0 <= lo <= point <= hi <= 1.0
