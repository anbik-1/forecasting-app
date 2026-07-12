"""Run a live ingestion cycle for a configured source.

Selects the source with ``--source`` (default ``spices_board``) and dispatches
to the correct fetcher/parser pair in :mod:`ingestion`.  Records an
:class:`IngestionRun` audit row (start / finish / status / count) exactly as
the previous MVP-Zero orchestrator did, so downstream forecast/dashboard code
continues to see a fully audited run.

Supported sources
-----------------

+------------------+--------------------------------------------------+---------------+
| ``--source``     | What it fetches                                  | Persists into |
+==================+==================================================+===============+
| ``spices_board`` | Spices Board India daily large-cardamom HTML     | price_facts   |
| ``agmarknet``    | data.gov.in Agmarknet ginger JSON                | price_facts   |
| ``kalimati``     | Kalimati wholesale ginger JSON (best-effort)     | price_facts   |
| ``kathmandu_post`` | Kathmandu Post RSS commodity mentions          | articles      |
+------------------+--------------------------------------------------+---------------+

Flags
-----
* ``--source NAME`` — which source to run (default: ``spices_board``).
* ``--dry-run`` — fetch + parse, log the count, but do NOT persist.  Safe to
  point at production DBs.

All configuration flows through :class:`shared.config.Config` — no hardcoded
URLs, regions, or credentials in this file.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime

# Source name → (registry_source_name, "price_fact" | "article")
_SOURCE_KINDS: dict[str, tuple[str, str]] = {}


def _build_source_map() -> dict[str, tuple[str, str]]:
    """Lazy: build the source dispatch table without importing shared at import time."""
    from shared.seed_data import (
        AGMARKNET_SOURCE_NAME,
        KALIMATI_SOURCE_NAME,
        KATHMANDU_POST_SOURCE_NAME,
        SPICES_BOARD_SOURCE_NAME,
    )

    return {
        "spices_board": (SPICES_BOARD_SOURCE_NAME, "price_fact"),
        "agmarknet": (AGMARKNET_SOURCE_NAME, "price_fact"),
        "kalimati": (KALIMATI_SOURCE_NAME, "price_fact"),
        "kathmandu_post": (KATHMANDU_POST_SOURCE_NAME, "article"),
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="himalayan-ingest",
        description="Run one live ingestion cycle for a configured source.",
    )
    parser.add_argument(
        "--source",
        default="spices_board",
        choices=["spices_board", "agmarknet", "kalimati", "kathmandu_post"],
        help="Which ingestion source to run (default: spices_board).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "Fetch and parse, but do NOT persist to the database. "
            "Useful for testing new sources against a shared DB."
        ),
    )
    return parser.parse_args(argv)


async def _fetch_and_parse_price_source(
    source: str, config, fetch_dt: datetime
) -> list:
    """Dispatch: fetch + parse a price-fact-producing source."""
    if source == "spices_board":
        from ingestion.spices_board import fetch_spices_board, parse_spices_board_html

        html = await fetch_spices_board(config=config)
        return parse_spices_board_html(
            html=html,
            source_url=config.spices_board_daily_url,
            fetch_dt=fetch_dt,
        )

    if source == "agmarknet":
        from ingestion.agmarknet import fetch_agmarknet, parse_agmarknet_payload

        payload = await fetch_agmarknet(config=config)
        return parse_agmarknet_payload(
            payload=payload,
            source_url=config.agmarknet_base_url,
            fetch_dt=fetch_dt,
        )

    if source == "kalimati":
        from ingestion.kalimati import fetch_kalimati, parse_kalimati_payload

        records = await fetch_kalimati(config=config)
        if not records:
            return []
        return parse_kalimati_payload(
            records=records,
            source_url=config.kalimati_api_url,
            fetch_dt=fetch_dt,
        )

    raise ValueError(f"Unknown price-fact source: {source!r}")


async def _fetch_and_parse_article_source(
    source: str, config, fetch_dt: datetime
) -> list:
    """Dispatch: fetch + parse an article-producing source."""
    if source == "kathmandu_post":
        from ingestion.kathmandu_post import fetch_kathmandu_post, parse_rss_bytes

        raw = await fetch_kathmandu_post(config=config)
        return parse_rss_bytes(raw, fetch_dt=fetch_dt)

    raise ValueError(f"Unknown article source: {source!r}")


def main(argv: list[str] | None = None) -> int:
    """Run one ingestion cycle end-to-end for the requested source."""
    args = _parse_args(argv)

    from sqlalchemy import select

    from ingestion.store import store_articles, store_facts
    from shared.config import Config
    from shared.db import session_scope
    from shared.logging import get_logger, set_correlation_id
    from shared.models import IngestionRun, SourceRegistry

    source_map = _build_source_map()
    if args.source not in source_map:  # pragma: no cover - argparse guards
        print(f"[ingestion] unknown source: {args.source}", file=sys.stderr)
        return 2

    registry_name, kind = source_map[args.source]

    log = get_logger(__name__)
    correlation_id = set_correlation_id()
    config = Config()

    log.info(
        "ingestion.start",
        source=args.source,
        registry_name=registry_name,
        dry_run=args.dry_run,
        correlation_id=correlation_id,
    )

    # ------------------------------------------------------------------ #
    # 1. Look up the source row + open an IngestionRun (unless --dry-run).
    # ------------------------------------------------------------------ #
    run_id: int | None = None
    source_id: int | None = None

    if not args.dry_run:
        try:
            with session_scope(config=config) as session:
                source_row = session.execute(
                    select(SourceRegistry).where(SourceRegistry.name == registry_name)
                ).scalar_one_or_none()
                if source_row is None:
                    raise RuntimeError(
                        f"Source row {registry_name!r} missing — run `make init-db` first."
                    )
                source_id = source_row.id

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
            log.info(
                "ingestion.run_opened",
                source=args.source,
                run_id=run_id,
                source_id=source_id,
            )
        except Exception as exc:  # noqa: BLE001
            log.error("ingestion.run_open_failed", source=args.source, error=repr(exc))
            return 1
    else:
        log.info("ingestion.dry_run_skipping_registry_write", source=args.source)

    # ------------------------------------------------------------------ #
    # 2. Fetch + parse + (optionally) store.
    # ------------------------------------------------------------------ #
    try:
        fetch_dt = datetime.now(UTC)
        log.info("ingestion.fetch_starting", source=args.source)

        if kind == "price_fact":
            facts = asyncio.run(
                _fetch_and_parse_price_source(args.source, config, fetch_dt)
            )
            log.info(
                "ingestion.parse_ok",
                source=args.source,
                facts_parsed=len(facts),
            )

            if args.dry_run:
                print(  # noqa: T201
                    f"[ingestion:dry-run] source={args.source} "
                    f"parsed_facts={len(facts)} correlation_id={correlation_id}"
                )
                return 0

            with session_scope(config=config) as session:
                inserted, skipped = store_facts(session, facts)
                run = session.get(IngestionRun, run_id) if run_id else None
                if run is not None:
                    run.finished_at = datetime.now(UTC)
                    run.status = "success"
                    run.facts_extracted = inserted
                    run.error_message = None
            log.info(
                "ingestion.complete",
                source=args.source,
                run_id=run_id,
                inserted=inserted,
                skipped=skipped,
            )
            print(  # noqa: T201
                f"[ingestion] source={args.source} run_id={run_id} "
                f"inserted={inserted} skipped={skipped} "
                f"correlation_id={correlation_id}"
            )
            return 0

        # kind == "article"
        claims = asyncio.run(
            _fetch_and_parse_article_source(args.source, config, fetch_dt)
        )
        log.info(
            "ingestion.parse_ok",
            source=args.source,
            claims_parsed=len(claims),
        )

        if args.dry_run:
            print(  # noqa: T201
                f"[ingestion:dry-run] source={args.source} "
                f"parsed_claims={len(claims)} correlation_id={correlation_id}"
            )
            return 0

        with session_scope(config=config) as session:
            inserted, skipped = store_articles(session, claims)
            run = session.get(IngestionRun, run_id) if run_id else None
            if run is not None:
                run.finished_at = datetime.now(UTC)
                run.status = "success"
                run.facts_extracted = inserted  # reuse the count column
                run.error_message = None
        log.info(
            "ingestion.complete",
            source=args.source,
            run_id=run_id,
            articles_inserted=inserted,
            articles_skipped=skipped,
        )
        print(  # noqa: T201
            f"[ingestion] source={args.source} run_id={run_id} "
            f"articles_inserted={inserted} articles_skipped={skipped} "
            f"correlation_id={correlation_id}"
        )
        return 0

    except Exception as exc:  # noqa: BLE001
        log.error("ingestion.failed", source=args.source, error=repr(exc), run_id=run_id)
        if not args.dry_run and run_id is not None:
            try:
                with session_scope(config=config) as session:
                    run = session.get(IngestionRun, run_id)
                    if run is not None:
                        run.finished_at = datetime.now(UTC)
                        run.status = "failure"
                        run.error_message = repr(exc)[:2000]
            except Exception as inner:  # noqa: BLE001
                log.error(
                    "ingestion.run_close_failed",
                    source=args.source,
                    error=repr(inner),
                )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
