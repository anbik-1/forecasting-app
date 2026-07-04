"""Run a full Spices Board ingestion cycle.

Fetches the live Spices Board India daily-price page, parses it, stores facts,
and records an :class:`IngestionRun` row (start/finish/status/count) so we
have a full audit trail.

Uses ``asyncio`` for the fetch; the parse + store steps are synchronous.

All configuration flows through :class:`shared.config.Config` — no hardcoded
URLs, regions, or credentials in this file.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime


def main() -> int:
    """Run one Spices Board ingestion cycle end-to-end.

    Returns
    -------
    int
        ``0`` on success, non-zero on failure.
    """
    from sqlalchemy import select

    from ingestion.spices_board import fetch_spices_board, parse_spices_board_html
    from ingestion.store import store_facts
    from shared.config import Config
    from shared.db import session_scope
    from shared.logging import get_logger, set_correlation_id
    from shared.models import IngestionRun, SourceRegistry
    from shared.seed_data import SPICES_BOARD_SOURCE_NAME

    log = get_logger(__name__)
    correlation_id = set_correlation_id()
    config = Config()

    log.info("ingestion.start", correlation_id=correlation_id)

    # ------------------------------------------------------------------ #
    # 1. Look up the source row + open an IngestionRun (status='running').
    # ------------------------------------------------------------------ #
    run_id: int | None = None
    source_id: int | None = None
    try:
        with session_scope(config=config) as session:
            source = session.execute(
                select(SourceRegistry).where(
                    SourceRegistry.name == SPICES_BOARD_SOURCE_NAME
                )
            ).scalar_one_or_none()
            if source is None:
                raise RuntimeError(
                    "Spices Board source row missing — run `make init-db` first."
                )
            source_id = source.id

            run = IngestionRun(
                source_id=source_id,
                started_at=datetime.now(UTC),
                status="running",
                facts_extracted=0,
                correlation_id=correlation_id,
            )
            session.add(run)
            session.flush()
            run_id = run.id
        log.info("ingestion.run_opened", run_id=run_id, source_id=source_id)
    except Exception as exc:  # noqa: BLE001
        log.error("ingestion.run_open_failed", error=repr(exc))
        return 1

    # ------------------------------------------------------------------ #
    # 2. Fetch + parse + store.  On any failure, mark the run as failed.
    # ------------------------------------------------------------------ #
    try:
        fetch_dt = datetime.now(UTC)
        log.info("ingestion.fetch_starting", url=config.spices_board_daily_url)
        html = asyncio.run(fetch_spices_board(config=config))
        log.info("ingestion.fetch_ok", bytes=len(html))

        facts = parse_spices_board_html(
            html=html,
            source_url=config.spices_board_daily_url,
            fetch_dt=fetch_dt,
        )
        log.info("ingestion.parse_ok", facts_parsed=len(facts))

        with session_scope(config=config) as session:
            inserted, skipped = store_facts(session, facts)

            # Close the run.
            run = session.get(IngestionRun, run_id)
            if run is not None:
                run.finished_at = datetime.now(UTC)
                run.status = "success"
                run.facts_extracted = inserted
                run.error_message = None
        log.info(
            "ingestion.complete",
            run_id=run_id,
            inserted=inserted,
            skipped=skipped,
        )
        print(  # noqa: T201 - CLI summary
            f"[ingestion] run_id={run_id} inserted={inserted} skipped={skipped} "
            f"correlation_id={correlation_id}"
        )
        return 0

    except Exception as exc:  # noqa: BLE001
        log.error("ingestion.failed", error=repr(exc), run_id=run_id)
        # Best-effort mark the run as failed.
        try:
            with session_scope(config=config) as session:
                run = session.get(IngestionRun, run_id) if run_id else None
                if run is not None:
                    run.finished_at = datetime.now(UTC)
                    run.status = "failure"
                    run.error_message = repr(exc)[:2000]
        except Exception as inner:  # noqa: BLE001
            log.error("ingestion.run_close_failed", error=repr(inner))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
