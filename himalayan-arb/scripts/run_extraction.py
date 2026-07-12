"""Run the U4 LLM Extraction Agent over pending articles.

Usage
-----
.. code-block:: bash

    python -m scripts.run_extraction --limit 10

The script:

1. Loads :class:`shared.config.Config` from env / ``.env``.
2. Picks a :class:`shared.llm_client.LLMClient` implementation — the mock
   when ``ANTHROPIC_API_KEY`` is unset, the real client otherwise.
3. Runs :func:`extraction.service.process_pending_articles` inside a single
   ``session_scope`` (commit on success, rollback on unhandled exception).

Exits 0 on success (even if some articles failed inside the batch — those
are surfaced via structured logs and the returned summary).
"""

from __future__ import annotations

import argparse
import asyncio
import functools
import sys


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="run_extraction",
        description="Run LLM extraction over pending articles.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        help="Max number of articles to process this run (default: 10).",
    )
    return parser.parse_args(argv)


async def _run(limit: int) -> int:
    from extraction.service import process_pending_articles
    from shared.config import Config
    from shared.db import session_scope
    from shared.llm_client import get_llm_client
    from shared.logging import get_logger, set_correlation_id

    log = get_logger(__name__)
    correlation_id = set_correlation_id()
    config = Config()

    # Bind session_scope so the LLM client can audit-log each call.
    session_factory = functools.partial(session_scope, config=config)
    llm_client = get_llm_client(config, session_factory=session_factory)

    log.info(
        "extraction.cli.start",
        correlation_id=correlation_id,
        limit=limit,
        llm_impl=type(llm_client).__name__,
    )

    try:
        with session_scope(config=config) as session:
            summary = await process_pending_articles(
                session=session,
                llm_client=llm_client,
                config=config,
                limit=limit,
            )
    except Exception as exc:  # noqa: BLE001 - script boundary
        log.error("extraction.cli.failed", error=repr(exc))
        print(f"[extraction] FAILED: {exc!r}", file=sys.stderr)  # noqa: T201
        return 1

    print("[extraction] summary:")  # noqa: T201
    print(f"  articles_scanned      = {summary.articles_scanned}")  # noqa: T201
    print(f"  articles_processed    = {summary.articles_processed}")  # noqa: T201
    print(f"  articles_out_of_scope = {summary.articles_out_of_scope}")  # noqa: T201
    print(f"  articles_failed       = {summary.articles_failed}")  # noqa: T201
    print(f"  facts_inserted        = {summary.facts_inserted}")  # noqa: T201
    print(f"  facts_skipped         = {summary.facts_skipped}")  # noqa: T201
    print(f"  correlation_id        = {correlation_id}")  # noqa: T201
    log.info("extraction.cli.complete", summary=summary.model_dump())
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    return asyncio.run(_run(limit=args.limit))


if __name__ == "__main__":
    raise SystemExit(main())
