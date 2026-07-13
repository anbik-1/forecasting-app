"""Backfill historical large-cardamom prices from the Spices Board archive.

The post-2026 ``daily-price-large.html`` page is a paginated archive
(``?page=N``, 10 auction rows per page, ~415 pages / ~4,100 records at the
time of writing).  This script walks the archive politely and persists every
row through the same :func:`ingestion.store.store_facts` dedup path as the
daily ingestion job, so it is idempotent and safe to re-run.

Politeness contract
-------------------
* One request every ``--delay`` seconds (default 3.0s — well under any
  reasonable ceiling for a public Government-of-India archive).
* Honest User-Agent from ``Config.http_user_agent``.
* ``--stop-after-seen N`` (default 3): stop once N *consecutive* pages
  insert zero new rows — meaning we've caught up with a previous backfill.
  Pass ``0`` to disable and walk every requested page.

Usage
-----
    python -m scripts.backfill_spices_board --pages 50
    python -m scripts.backfill_spices_board --pages 415 --delay 3.0   # full history

An :class:`~shared.models.IngestionRun` audit row is recorded for the whole
backfill (status ``success`` / ``partial`` / ``failure``).
"""

from __future__ import annotations

import argparse
import asyncio
import time
from datetime import UTC, datetime


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="himalayan-backfill-spices-board",
        description="Backfill the Spices Board large-cardamom auction archive.",
    )
    parser.add_argument(
        "--pages",
        type=int,
        default=30,
        help="Maximum number of archive pages to fetch (default: 30).",
    )
    parser.add_argument(
        "--start-page",
        type=int,
        default=1,
        help="Archive page to start from (default: 1 = most recent).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=3.0,
        help="Seconds to sleep between page fetches (default: 3.0).",
    )
    parser.add_argument(
        "--stop-after-seen",
        type=int,
        default=3,
        help=(
            "Stop after this many consecutive pages with zero new inserts "
            "(default: 3; pass 0 to disable early-stop)."
        ),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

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

    if args.pages < 1 or args.start_page < 1:
        print("[backfill] --pages and --start-page must be >= 1")  # noqa: T201
        return 2

    # Open one audit run for the whole backfill.
    run_id: int | None = None
    with session_scope(config=config) as session:
        source_row = session.execute(
            select(SourceRegistry).where(
                SourceRegistry.name == SPICES_BOARD_SOURCE_NAME
            )
        ).scalar_one_or_none()
        if source_row is None:
            print(  # noqa: T201
                "[backfill] source registry row missing — run `make init-db` first."
            )
            return 2
        run = IngestionRun(
            source_id=source_row.id,
            started_at=datetime.now(UTC),
            status="running",
            facts_extracted=0,
            correlation_id=correlation_id,
        )
        session.add(run)
        session.flush()
        run_id = run.id

    base_url = config.spices_board_daily_url
    total_inserted = 0
    total_skipped = 0
    pages_fetched = 0
    consecutive_seen = 0
    failed = False

    log.info(
        "backfill.start",
        base_url=base_url,
        pages=args.pages,
        start_page=args.start_page,
        delay=args.delay,
        correlation_id=correlation_id,
    )

    try:
        for page in range(args.start_page, args.start_page + args.pages):
            if pages_fetched > 0:
                time.sleep(args.delay)

            url = base_url if page == 1 else f"{base_url}?page={page}"
            fetch_dt = datetime.now(UTC)
            try:
                html = asyncio.run(fetch_spices_board(config=config, url=url))
                # source_url is stamped with the CANONICAL base URL, not the
                # paginated URL: the store's dedup key includes source_url,
                # and archive rows drift across page numbers as new auctions
                # land — per-page URLs would defeat idempotency.
                facts = parse_spices_board_html(
                    html=html, source_url=base_url, fetch_dt=fetch_dt
                )
            except Exception as exc:  # noqa: BLE001 - one bad page must not kill the walk
                log.error("backfill.page_failed", page=page, error=repr(exc))
                print(f"[backfill] page={page} FAILED: {exc!r}")  # noqa: T201
                failed = True
                pages_fetched += 1
                continue

            pages_fetched += 1
            if not facts:
                log.info("backfill.page_empty", page=page)
                print(f"[backfill] page={page} rows=0 — end of archive?")  # noqa: T201
                break

            with session_scope(config=config) as session:
                inserted, skipped = store_facts(session, facts)
            total_inserted += inserted
            total_skipped += skipped
            log.info(
                "backfill.page_done",
                page=page,
                rows=len(facts),
                inserted=inserted,
                skipped=skipped,
            )
            print(  # noqa: T201
                f"[backfill] page={page} rows={len(facts)} "
                f"inserted={inserted} skipped={skipped}"
            )

            if args.stop_after_seen > 0:
                consecutive_seen = consecutive_seen + 1 if inserted == 0 else 0
                if consecutive_seen >= args.stop_after_seen:
                    log.info("backfill.caught_up", page=page)
                    print(  # noqa: T201
                        f"[backfill] {consecutive_seen} consecutive fully-seen "
                        f"pages — caught up, stopping early."
                    )
                    break
    finally:
        status = "failure" if (failed and total_inserted == 0) else (
            "partial" if failed else "success"
        )
        with session_scope(config=config) as session:
            run = session.get(IngestionRun, run_id)
            if run is not None:
                run.finished_at = datetime.now(UTC)
                run.status = status
                run.facts_extracted = total_inserted

    print(  # noqa: T201
        f"[backfill] DONE pages_fetched={pages_fetched} "
        f"inserted={total_inserted} skipped={total_skipped} "
        f"status={status} run_id={run_id} correlation_id={correlation_id}"
    )
    return 0 if status != "failure" else 1


if __name__ == "__main__":
    raise SystemExit(main())
