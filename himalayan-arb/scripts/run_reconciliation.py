"""CLI runner: execute one :class:`ReconciliationAgent.run` invocation.

Usage
-----
::

    python -m scripts.run_reconciliation --lookback-days 14
    himalayan-reconcile --lookback-days 7

Exit codes
----------
* ``0`` on success (regardless of whether conflicts were found).
* ``1`` on unhandled exceptions.

All configuration flows through :class:`shared.config.Config`; no hardcoded
DB URLs or thresholds live in this file.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date

from reconciliation.agent import ReconciliationAgent
from shared.config import Config
from shared.db import session_scope
from shared.logging import get_logger

_LOGGER = get_logger(__name__)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        prog="himalayan-reconcile",
        description=(
            "Run the reconciliation agent over price_facts in a sliding "
            "lookback window and persist any divergences as conflict rows."
        ),
    )
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=7,
        help="Size of the sliding window in days (default: 7).",
    )
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=None,
        help="ISO date (YYYY-MM-DD) for the window end; default: today (UTC).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point.  Returns process exit code."""
    args = _parse_args(argv)

    try:
        cfg = Config()
        agent = ReconciliationAgent()
        with session_scope(config=cfg) as session:
            summary = agent.run(
                session,
                lookback_days=args.lookback_days,
                as_of=args.as_of,
            )
        # Human-readable summary line — parsable by log shippers.
        print(
            "reconciliation complete: "
            f"correlation_id={summary.correlation_id} "
            f"conflicts_found={summary.conflicts_found} "
            f"conflicts_new={summary.conflicts_new} "
            f"started_at={summary.started_at.isoformat()} "
            f"finished_at={summary.finished_at.isoformat()}"
        )
        return 0
    except Exception as exc:  # noqa: BLE001 - top-level guard
        _LOGGER.exception("reconciliation.cli.fatal", error=str(exc))
        return 1


if __name__ == "__main__":  # pragma: no cover - script entry
    sys.exit(main())
