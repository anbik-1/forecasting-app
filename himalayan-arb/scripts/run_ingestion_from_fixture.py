"""Fixture-based ingestion: parse the local fixture HTML and store facts.

*For testing/demo without hitting the live Spices Board site.*  Uses
``tests/fixtures/spices_board_sample.html`` — a hand-crafted plausible copy
of the real page's markup.  Records an :class:`IngestionRun` row exactly as
``scripts.run_ingestion`` would, so downstream forecast/dashboard code sees
a fully audited run.

All configuration still flows through :class:`shared.config.Config`; the
only difference from the live orchestrator is the HTML source.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path


def _fixture_path() -> Path:
    """Resolve the fixture HTML path relative to the repo root."""
    # This file lives at ``<repo>/scripts/run_ingestion_from_fixture.py``.
    return (
        Path(__file__).resolve().parent.parent
        / "tests"
        / "fixtures"
        / "spices_board_sample.html"
    )


def main() -> int:
    """Ingest the fixture HTML into the configured DB.

    Returns
    -------
    int
        ``0`` on success, non-zero on failure.
    """
    from sqlalchemy import select

    from ingestion.spices_board import parse_spices_board_html
    from ingestion.store import store_facts
    from shared.config import Config
    from shared.db import session_scope
    from shared.logging import get_logger, set_correlation_id
    from shared.models import IngestionRun, SourceRegistry
    from shared.seed_data import SPICES_BOARD_SOURCE_NAME

    log = get_logger(__name__)
    correlation_id = set_correlation_id()
    config = Config()

    fixture = _fixture_path()
    if not fixture.exists():
        log.error("fixture_ingest.missing_fixture", path=str(fixture))
        return 1

    log.info(
        "fixture_ingest.start",
        correlation_id=correlation_id,
        fixture=str(fixture),
    )

    run_id: int | None = None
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
            run = IngestionRun(
                source_id=source.id,
                started_at=datetime.now(UTC),
                status="running",
                facts_extracted=0,
                correlation_id=correlation_id,
            )
            session.add(run)
            session.flush()
            run_id = run.id

        html = fixture.read_text(encoding="utf-8")
        fetch_dt = datetime.now(UTC)
        facts = parse_spices_board_html(
            html=html,
            source_url=config.spices_board_daily_url,
            fetch_dt=fetch_dt,
        )
        log.info("fixture_ingest.parsed", facts=len(facts))

        with session_scope(config=config) as session:
            inserted, skipped = store_facts(session, facts)
            run = session.get(IngestionRun, run_id)
            if run is not None:
                run.finished_at = datetime.now(UTC)
                run.status = "success"
                run.facts_extracted = inserted
                run.error_message = None

        print(  # noqa: T201 - CLI summary
            f"[fixture-ingest] run_id={run_id} inserted={inserted} "
            f"skipped={skipped} correlation_id={correlation_id}"
        )
        return 0

    except Exception as exc:  # noqa: BLE001
        log.error("fixture_ingest.failed", error=repr(exc))
        try:
            with session_scope(config=config) as session:
                run = session.get(IngestionRun, run_id) if run_id else None
                if run is not None:
                    run.finished_at = datetime.now(UTC)
                    run.status = "failure"
                    run.error_message = repr(exc)[:2000]
        except Exception as inner:  # noqa: BLE001
            log.error("fixture_ingest.run_close_failed", error=repr(inner))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
