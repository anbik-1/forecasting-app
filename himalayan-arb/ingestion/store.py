"""Persistence helpers for ingestion output.

Bridges :class:`ingestion.schemas.ScrapedPriceFact` (owned by P4) to
``shared.models.PriceFact`` (owned by P2). Deliberately uses **lazy imports**
of ``shared.models`` and ``shared.db`` so this module can be imported even
before P2's persistence layer is complete — for example, when P4's parser
tests run in isolation.
"""

from __future__ import annotations

import logging
from typing import Any

from ingestion.schemas import ScrapedPriceFact
from shared.exceptions import IngestionError
from shared.logging import get_logger

_log = get_logger(__name__)
_stdlog = logging.getLogger(__name__)


def store_facts(
    session: Any,
    scraped_facts: list[ScrapedPriceFact],
) -> tuple[int, int]:
    """Persist scraped facts into the ``price_facts`` table.

    Idempotent: if a fact with the same
    ``(commodity, grade, location, event_date, source_url)`` tuple already
    exists, it is skipped (NOT overwritten — value stability matters for
    downstream forecast reproducibility). Duplicates within the input list
    are also collapsed.

    Parameters
    ----------
    session:
        Active SQLAlchemy 2.x :class:`~sqlalchemy.orm.Session`. Caller is
        responsible for the transaction boundary (commit / rollback) —
        typically via :func:`shared.db.session_scope`.
    scraped_facts:
        List of DTOs produced by an ingestion parser (currently only
        :func:`ingestion.spices_board.parse_spices_board_html`).

    Returns
    -------
    tuple[int, int]
        ``(inserted_count, skipped_count)``.

    Raises
    ------
    IngestionError
        If ``shared.models`` (P2) is not available at call time.
    """
    if not scraped_facts:
        _log.info("store_facts.empty_input")
        return (0, 0)

    # Lazy imports — never at module top-level. See module docstring.
    try:
        from shared.models import PriceFact  # type: ignore[import-not-found]
    except ImportError as exc:
        raise IngestionError(
            "shared.models.PriceFact unavailable — persistence layer (P2) "
            "not ready. Did you run P2 code generation?",
            context={"import_error": repr(exc)},
        ) from exc

    from sqlalchemy import select

    inserted = 0
    skipped = 0
    seen_in_batch: set[tuple[str, str, str, Any, str]] = set()

    for fact in scraped_facts:
        key = (
            fact.commodity,
            fact.grade,
            fact.location,
            fact.event_date,
            fact.source_url,
        )

        if key in seen_in_batch:
            skipped += 1
            _log.debug("store_facts.duplicate_in_batch", key=key)
            continue
        seen_in_batch.add(key)

        # DB-level idempotency check.
        stmt = (
            select(PriceFact)
            .where(PriceFact.commodity == fact.commodity)
            .where(PriceFact.grade == fact.grade)
            .where(PriceFact.location == fact.location)
            .where(PriceFact.event_date == fact.event_date)
            .where(PriceFact.source_url == fact.source_url)
            .limit(1)
        )
        existing = session.execute(stmt).scalar_one_or_none()
        if existing is not None:
            skipped += 1
            _log.debug("store_facts.exists_in_db", key=key)
            continue

        row = PriceFact(
            commodity=fact.commodity,
            grade=fact.grade,
            form=fact.form,
            value_numeric=fact.value_numeric,
            unit=fact.unit,
            location=fact.location,
            event_date=fact.event_date,
            fetch_datetime=fact.fetch_datetime,
            source_url=fact.source_url,
            source_tier=fact.source_tier,
            confidence=fact.confidence,
            extraction_note=fact.extraction_note,
        )
        session.add(row)
        inserted += 1

    session.flush()  # surface IntegrityErrors here, before caller commits

    _log.info(
        "store_facts.complete",
        inserted=inserted,
        skipped=skipped,
        input_size=len(scraped_facts),
    )
    _stdlog.info(
        "store_facts inserted=%d skipped=%d input=%d",
        inserted,
        skipped,
        len(scraped_facts),
    )
    return (inserted, skipped)


__all__ = ["store_facts"]
