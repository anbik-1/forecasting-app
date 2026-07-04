"""Backtest harness — validation gate before real capital is deployed.

The backtest package replays hand-compiled historical shock events
(:mod:`backtest.scenarios`) against the current forecast engine under
strict point-in-time discipline and scores the results.  Every event
cites a research source in ``aidlc-docs/inception/research/01-market-analysis.md``
and every date/magnitude approximation is annotated inline.

Public entry points:

* :class:`backtest.harness.BacktestHarness` — orchestrator.
* :func:`backtest.scoring.hit_rate` and friends — pure scoring helpers.
* :func:`backtest.report.generate_report` — Markdown / JSON output.
* Scenarios: :data:`backtest.scenarios.HISTORICAL_SHOCKS_V1`.
"""

from backtest.schemas import (
    BacktestEvent,
    BacktestResult,
    BacktestRunSummary,
    BacktestScenario,
)

__all__ = [
    "BacktestEvent",
    "BacktestResult",
    "BacktestRunSummary",
    "BacktestScenario",
]
