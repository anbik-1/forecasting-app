"""Unified worker entry point.

Called both from EventBridge Fargate task overrides and from local docker
invocations.  Dispatches on ``--task`` to the correct existing script.

Task table
----------
+---------------+------------------------------------------------------------+
| ``--task``    | Effect                                                     |
+===============+============================================================+
| ``ingest``    | Runs ``scripts.run_ingestion.main`` for ``--source NAME``. |
| ``extract``   | Runs ``scripts.run_extraction.main``.                      |
| ``reconcile`` | Runs ``scripts.run_reconciliation.main``.                  |
| ``forecast``  | Runs ``scripts.run_forecast.main``.                        |
| ``alerts``    | Runs ``scripts.run_alerts.main``.                          |
| ``backtest``  | Runs ``scripts.run_backtest.main``.                        |
| ``scheduler`` | Runs the in-process ``worker.scheduler`` daemon (local-dev)|
| ``migrate``   | ``alembic upgrade head`` + seed reference data (one-off).  |
+---------------+------------------------------------------------------------+

All configuration flows through :class:`shared.config.Config` — no hardcoded
URLs, regions, or credentials in this module.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable

_TASKS = (
    "ingest",
    "extract",
    "reconcile",
    "forecast",
    "alerts",
    "backtest",
    "scheduler",
    "migrate",
)

_log = logging.getLogger(__name__)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="worker.main",
        description=(
            "Unified worker entry point.  Dispatches on --task to the "
            "correct existing script.  See ``worker/main.py`` docstring for "
            "the task table."
        ),
    )
    parser.add_argument(
        "--task",
        choices=_TASKS,
        required=True,
        help="Which task to run.",
    )
    parser.add_argument(
        "--source",
        default=None,
        help=(
            "Source name (required for --task ingest, ignored otherwise). "
            "One of: spices_board, agmarknet, kalimati, kathmandu_post."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Passed through to run_ingestion.main for --task ingest.",
    )
    return parser


def _dispatch_ingest(args: argparse.Namespace) -> int:
    if not args.source:
        _log.error(
            "worker.main --task ingest requires --source NAME "
            "(one of spices_board, agmarknet, kalimati, kathmandu_post)."
        )
        return 2

    from scripts.run_ingestion import main as run_ingestion_main

    argv: list[str] = ["--source", args.source]
    if args.dry_run:
        argv.append("--dry-run")
    return int(run_ingestion_main(argv) or 0)


def _dispatch_extract(_: argparse.Namespace) -> int:
    from scripts.run_extraction import main as run_extraction_main

    return int(run_extraction_main([]) or 0)


def _dispatch_reconcile(_: argparse.Namespace) -> int:
    from scripts.run_reconciliation import main as run_reconciliation_main

    return int(run_reconciliation_main([]) or 0)


def _dispatch_forecast(_: argparse.Namespace) -> int:
    from scripts.run_forecast import main as run_forecast_main

    return int(run_forecast_main() or 0)


def _dispatch_alerts(_: argparse.Namespace) -> int:
    from scripts.run_alerts import main as run_alerts_main

    return int(run_alerts_main() or 0)


def _dispatch_backtest(_: argparse.Namespace) -> int:
    from scripts.run_backtest import main as run_backtest_main

    return int(run_backtest_main([]) or 0)


def _dispatch_scheduler(_: argparse.Namespace) -> int:
    from worker.scheduler import build_scheduler

    build_scheduler().run_forever()
    return 0


def _dispatch_migrate(_: argparse.Namespace) -> int:
    """Bring the DB to head (alembic) then seed reference data (idempotent).

    Run as a one-off Fargate task after deploy (``--task migrate``). Alembic's
    ``env.py`` resolves the URL from :class:`shared.config.Config`, which in AWS
    assembles the Aurora ``postgresql+psycopg://`` URL from the RDS_* task-def
    vars. ``alembic.ini`` uses ``script_location = %(here)s`` so it is
    self-locating regardless of CWD.
    """
    from pathlib import Path

    from alembic import command
    from alembic.config import Config as AlembicConfig

    ini_path = Path(__file__).resolve().parent.parent / "migrations" / "alembic.ini"
    _log.info("worker.migrate.alembic_upgrade ini=%s", ini_path)
    # "heads" (plural): the migration tree currently has multiple heads (a
    # branch), so the singular "head" is ambiguous and errors.
    command.upgrade(AlembicConfig(str(ini_path)), "heads")

    # Seed reference data + event calendar. init_db is idempotent; its
    # create_all is a no-op against the just-migrated schema.
    from scripts.init_db import main as init_db_main

    return int(init_db_main() or 0)


_DISPATCH: dict[str, Callable[[argparse.Namespace], int]] = {
    "ingest": _dispatch_ingest,
    "extract": _dispatch_extract,
    "reconcile": _dispatch_reconcile,
    "forecast": _dispatch_forecast,
    "alerts": _dispatch_alerts,
    "backtest": _dispatch_backtest,
    "scheduler": _dispatch_scheduler,
    "migrate": _dispatch_migrate,
}


def main(argv: list[str] | None = None) -> int:
    """Parse argv and dispatch. Returns an integer exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    # Structured-log configuration is applied by shared.logging on first import
    # of any downstream module; bare stdlib logging here just for start banner.
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    _log.info(
        "worker.main.start task=%s source=%s dry_run=%s",
        args.task, args.source, args.dry_run,
    )

    dispatcher = _DISPATCH[args.task]
    try:
        rc = dispatcher(args)
    except Exception:  # noqa: BLE001 - Fargate task; surface via non-zero rc
        _log.exception("worker.main.crash task=%s", args.task)
        return 1
    _log.info("worker.main.end task=%s rc=%d", args.task, rc)
    return rc


if __name__ == "__main__":
    sys.exit(main())
