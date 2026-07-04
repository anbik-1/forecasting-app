"""CLI entry point for the U7 backtest harness.

Usage::

    python -m scripts.run_backtest --scenario historical_shocks_v1 \\
        --layer-b disabled --output backtest_report.md

The command exits ``0`` on a successful run, ``1`` on any hard failure
(scenario not found, forecast callable errors that escape the harness,
persistence errors).  ``0`` is returned even when the hit-rate is low —
poor hit-rate is a signal, not a crash.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="run_backtest",
        description=(
            "Replay a historical shock scenario against the forecast engine "
            "under point-in-time discipline and emit a scored report."
        ),
    )
    p.add_argument(
        "--scenario",
        default="historical_shocks_v1",
        help="Scenario id (see backtest/scenarios.py).",
    )
    p.add_argument(
        "--layer-b",
        choices=("enabled", "disabled"),
        default="disabled",
        help="Enable or disable LLM Layer B (default: disabled).",
    )
    p.add_argument(
        "--output",
        default="backtest_report.md",
        help="Path to write the Markdown report to.",
    )
    p.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output report format (default: markdown).",
    )
    p.add_argument(
        "--no-persist",
        action="store_true",
        help="Skip writing to the backtest_runs / backtest_results tables.",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    """CLI main.  Returns a process exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    # Imports pushed inside main so `--help` is fast + import errors don't
    # tank ``argparse -h``.
    from backtest.harness import BacktestHarness
    from backtest.report import generate_report
    from backtest.scenarios import SCENARIOS
    from forecast.engine import MODEL_VERSION, forecast_price

    if args.scenario not in SCENARIOS:
        print(  # noqa: T201
            f"[backtest] ERROR: unknown scenario {args.scenario!r}. "
            f"Available: {sorted(SCENARIOS)}",
            file=sys.stderr,
        )
        return 1

    scenario = SCENARIOS[args.scenario]

    session_factory = None
    if not args.no_persist:
        try:
            from shared.config import Config
            from shared.db import get_engine, get_session_factory, init_schema

            engine = get_engine(Config())
            init_schema(engine)  # idempotent
            session_factory = get_session_factory(engine)
        except Exception as exc:  # noqa: BLE001
            print(  # noqa: T201
                f"[backtest] persistence disabled (setup failed): {exc!r}",
                file=sys.stderr,
            )
            session_factory = None

    harness = BacktestHarness(
        session_factory=session_factory,
        model_version=MODEL_VERSION,
    )
    layer_b_enabled = args.layer_b == "enabled"

    print(  # noqa: T201
        f"[backtest] scenario={scenario.scenario_id} "
        f"events={len(scenario.events)} layer_b_enabled={layer_b_enabled}"
    )

    summary = harness.run_scenario(
        scenario,
        forecast_fn=forecast_price,
        layer_b_enabled=layer_b_enabled,
    )

    report = generate_report(summary, output_format=args.format)
    Path(args.output).write_text(report, encoding="utf-8")

    print(  # noqa: T201
        f"[backtest] total_events={summary.total_events} "
        f"hits={summary.hits} "
        f"hit_rate={summary.hit_rate:.2%} "
        f"false_positives={summary.false_positives} "
        f"avg_latency_days={summary.avg_latency_days}"
    )
    print(f"[backtest] report written to {args.output}")  # noqa: T201

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
