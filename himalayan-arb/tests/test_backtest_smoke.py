"""End-to-end smoke test for the rules-only backtest.

Runs a compact scenario against the real :func:`forecast.engine.forecast_price`
and asserts that:

1. The harness completes without raising.
2. The reported hit-rate is a valid number in [0.0, 1.0].
3. total_events > 0.

Intentionally does NOT pin an exact hit-rate — the number is a discovery,
documented in the U7 delivery summary, not a contract.
"""

from __future__ import annotations

from backtest.harness import BacktestHarness
from backtest.scenarios import HISTORICAL_SHOCKS_V1
from forecast.engine import forecast_price


def test_rules_only_backtest_completes_and_produces_hit_rate() -> None:
    """Full historical_shocks_v1 scenario end-to-end, rules only."""
    summary = BacktestHarness().run_scenario(
        HISTORICAL_SHOCKS_V1,
        forecast_fn=forecast_price,
        layer_b_enabled=False,
    )
    # Basic sanity — the harness produced a summary at all.
    assert summary is not None
    assert summary.total_events > 0
    assert summary.total_events == len(HISTORICAL_SHOCKS_V1.events)

    # Hit-rate must be a well-formed probability.
    assert isinstance(summary.hit_rate, float)
    assert 0.0 <= summary.hit_rate <= 1.0
    # hits must be consistent with total.
    assert 0 <= summary.hits <= summary.total_events
    # Per-event results present.
    assert len(summary.results) == summary.total_events
