"""Batch extraction service — reads pending :class:`~shared.models.Article`
rows, runs :class:`~extraction.agent.ExtractionAgent`, and persists the
resulting facts via :func:`ingestion.store.store_facts`.

Idempotent: after a successful run the ``Article.extracted`` flag flips to
``True`` and the article is skipped on subsequent invocations.  Failures
leave the flag alone so the article is retried next run.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import select

from extraction.agent import ExtractionAgent
from extraction.schemas import ArticleClaim, ExtractionRunSummary
from ingestion.store import store_facts
from shared.logging import get_logger

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from shared.llm_client import LLMClient

_log = get_logger(__name__)


def _article_to_claim(article) -> ArticleClaim:  # noqa: ANN001
    """Project a :class:`shared.models.Article` ORM row into :class:`ArticleClaim`."""
    body = article.summary or ""
    return ArticleClaim(
        id=article.id,
        title=article.title,
        body=body,
        source_url=article.source_url,
        published_date=(
            article.published_date.date()
            if article.published_date is not None
            else None
        ),
        fetch_datetime=article.fetched_at or datetime.now(UTC),
        matched_keywords=list(article.matched_keywords or []),
        source_tier=3,
    )


async def process_pending_articles(
    session: Session,
    llm_client: LLMClient,
    config,  # noqa: ANN001 - avoid Config import cycle
    limit: int = 20,
) -> ExtractionRunSummary:
    """Process up to ``limit`` articles where ``extracted=False``.

    Parameters
    ----------
    session:
        Active SQLAlchemy session.  Caller manages the transaction boundary
        (typical: wrap the call in :func:`shared.db.session_scope`).
    llm_client:
        LLM client (real or mock).
    config:
        :class:`shared.config.Config` — currently only used for structured
        logging, but reserved for future prompt-cost limits.
    limit:
        Max articles processed per call (default 20).

    Returns
    -------
    ExtractionRunSummary
        Counts of scanned / processed / out-of-scope / failed articles and
        inserted / skipped facts.
    """
    from shared.models import Article  # deferred import to avoid cycles

    agent = ExtractionAgent(llm_client=llm_client)

    stmt = (
        select(Article)
        .where(Article.extracted.is_(False))
        .order_by(Article.id.asc())
        .limit(limit)
    )
    articles = list(session.execute(stmt).scalars().all())

    scanned = len(articles)
    processed = 0
    out_of_scope = 0
    failed = 0
    facts_inserted = 0
    facts_skipped = 0

    for article in articles:
        try:
            claim = _article_to_claim(article)
            result = await agent.extract_from_article(claim)
            if result.is_out_of_scope:
                out_of_scope += 1
                _log.info(
                    "extraction.service.out_of_scope",
                    article_id=article.id,
                    reason=result.out_of_scope_reason,
                )
            elif result.facts:
                inserted, skipped = store_facts(session, list(result.facts))
                facts_inserted += inserted
                facts_skipped += skipped
                processed += 1
            else:
                processed += 1
            article.extracted = True
        except Exception as exc:  # noqa: BLE001 - service boundary
            failed += 1
            _log.warning(
                "extraction.service.article_failed",
                article_id=article.id,
                error=repr(exc),
            )
            # Do NOT mark the article extracted=True so it retries later.

    session.flush()
    return ExtractionRunSummary(
        articles_scanned=scanned,
        articles_processed=processed,
        articles_out_of_scope=out_of_scope,
        articles_failed=failed,
        facts_inserted=facts_inserted,
        facts_skipped=facts_skipped,
    )


__all__ = ["process_pending_articles"]
