"""Simple in-process scheduler for LOCAL-DEV ingestion (worker daemon).

Reads :class:`~shared.models.SourceRegistry` for enabled sources with
``poll_frequency_hours > 0`` and — every ``tick_seconds`` — runs any source
whose ``last_fetched_at`` is older than its polling window.  After each
source runs, ``last_fetched_at``, ``last_success_at`` / ``last_error`` are
updated in the registry.  Every scheduler iteration gets a fresh
correlation id that stamps every log line during that iteration.

.. important::
    This daemon is **local-dev only**.  On AWS the same fetchers are invoked
    by EventBridge cron rules — one rule per source, at the same cadence
    stored in ``sources_registry.poll_frequency_hours``.  The scheduler code
    exists so a developer can run ``python -m worker.scheduler`` locally and
    get the same behaviour without spinning up EventBridge.

Design notes for testability
----------------------------
* All time is fed in through :func:`now_fn` (defaults to
  ``datetime.now(UTC)``) so tests inject a fake clock.
* :func:`sleep_fn` (defaults to :func:`time.sleep`) is likewise injectable —
  tests set it to a no-op and drive iterations manually.
* Fetcher lookup goes through a plain ``dict[str, Awaitable]``.  Tests pass
  in their own fetcher mapping; production uses :func:`default_fetchers`.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from shared.logging import get_logger, set_correlation_id

if TYPE_CHECKING:
    from shared.config import Config

_log = get_logger(__name__)
_stdlog = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Fetcher registry — maps registry_source_name → async callable that runs one
# ingestion cycle and returns the count of inserted rows (or claims).
# ---------------------------------------------------------------------------


FetcherResult = tuple[int, int]  # (inserted, skipped)
FetcherFn = Callable[["Config"], Awaitable[FetcherResult]]


async def _run_spices_board(config: "Config") -> FetcherResult:
    """Live Spices Board fetch → parse → persist. Returns (inserted, skipped)."""
    from ingestion.spices_board import fetch_spices_board, parse_spices_board_html
    from ingestion.store import store_facts
    from shared.db import session_scope

    fetch_dt = datetime.now(UTC)
    html = await fetch_spices_board(config=config)
    facts = parse_spices_board_html(
        html=html, source_url=config.spices_board_daily_url, fetch_dt=fetch_dt
    )
    with session_scope(config=config) as session:
        return store_facts(session, facts)


async def _run_agmarknet(config: "Config") -> FetcherResult:
    """Live Agmarknet fetch → parse → persist. Raises if key missing."""
    from ingestion.agmarknet import fetch_agmarknet, parse_agmarknet_payload
    from ingestion.store import store_facts
    from shared.db import session_scope

    fetch_dt = datetime.now(UTC)
    payload = await fetch_agmarknet(config=config)
    facts = parse_agmarknet_payload(
        payload=payload, source_url=config.agmarknet_base_url, fetch_dt=fetch_dt
    )
    with session_scope(config=config) as session:
        return store_facts(session, facts)


async def _run_kalimati(config: "Config") -> FetcherResult:
    """Best-effort Kalimati fetch → parse → persist. Never raises internally."""
    from ingestion.kalimati import fetch_kalimati, parse_kalimati_payload
    from ingestion.store import store_facts
    from shared.db import session_scope

    fetch_dt = datetime.now(UTC)
    records = await fetch_kalimati(config=config)
    if not records:
        return (0, 0)
    facts = parse_kalimati_payload(
        records=records, source_url=config.kalimati_api_url, fetch_dt=fetch_dt
    )
    with session_scope(config=config) as session:
        return store_facts(session, facts)


async def _run_kathmandu_post(config: "Config") -> FetcherResult:
    """Kathmandu Post fetch → filter → persist articles."""
    from ingestion.kathmandu_post import fetch_kathmandu_post, parse_rss_bytes
    from ingestion.store import store_articles
    from shared.db import session_scope

    fetch_dt = datetime.now(UTC)
    raw = await fetch_kathmandu_post(config=config)
    claims = parse_rss_bytes(raw, fetch_dt=fetch_dt)
    with session_scope(config=config) as session:
        return store_articles(session, claims)


def default_fetchers() -> dict[str, FetcherFn]:
    """Return the production fetcher-registry keyed by ``SourceRegistry.name``.

    The mapping resolves lazily inside each callable so importing this module
    doesn't force-import every ingestion source (some of which may pull in
    optional deps).
    """
    # Late import so this module is importable when shared isn't ready yet.
    from shared.seed_data import (
        AGMARKNET_SOURCE_NAME,
        KALIMATI_SOURCE_NAME,
        KATHMANDU_POST_SOURCE_NAME,
        SPICES_BOARD_SOURCE_NAME,
    )

    return {
        SPICES_BOARD_SOURCE_NAME: _run_spices_board,
        AGMARKNET_SOURCE_NAME: _run_agmarknet,
        KALIMATI_SOURCE_NAME: _run_kalimati,
        KATHMANDU_POST_SOURCE_NAME: _run_kathmandu_post,
    }


# ---------------------------------------------------------------------------
# Scheduler
# ---------------------------------------------------------------------------


@dataclass
class Scheduler:
    """In-process scheduler for local-dev source polling.

    Attributes
    ----------
    config:
        Application config (used for DB URL + HTTP settings).
    fetchers:
        Map of ``SourceRegistry.name`` → async fetcher callable.
    tick_seconds:
        How long to sleep between iterations of :meth:`run_forever`.
        Defaults to 60s; overridden to 0 in tests.
    now_fn:
        Injected "current time" function.  Defaults to real UTC now.
    sleep_fn:
        Injected sleeper.  Defaults to :func:`time.sleep`; tests set to a
        no-op to prevent real waits.
    """

    config: "Config"
    fetchers: dict[str, FetcherFn] = field(default_factory=default_fetchers)
    tick_seconds: float = 60.0
    now_fn: Callable[[], datetime] = field(
        default_factory=lambda: (lambda: datetime.now(UTC))
    )
    sleep_fn: Callable[[float], None] = field(default_factory=lambda: time.sleep)

    # ------------------------------------------------------------------ due
    def _is_due(self, source_row: Any, now: datetime) -> bool:
        """Return True if ``source_row`` should be polled at ``now``."""
        if not source_row.enabled:
            return False
        if source_row.poll_frequency_hours <= 0:
            return False
        if source_row.last_fetched_at is None:
            return True
        # Ensure tz-awareness before subtracting.
        last = source_row.last_fetched_at
        if last.tzinfo is None:
            last = last.replace(tzinfo=UTC)
        due_at = last + timedelta(hours=source_row.poll_frequency_hours)
        return now >= due_at

    # ------------------------------------------------------------------ one
    def _run_source(self, source_row: Any) -> tuple[bool, str | None]:
        """Run a single source. Returns ``(success, error_message)``.

        Errors are caught locally so one bad source doesn't stall the loop.
        """
        name = source_row.name
        fetcher = self.fetchers.get(name)
        if fetcher is None:
            msg = f"no registered fetcher for source {name!r}"
            _log.warning("scheduler.unknown_source", source=name, message=msg)
            _stdlog.warning("scheduler.unknown_source source=%s", name)
            return (False, msg)

        try:
            inserted, skipped = asyncio.run(fetcher(self.config))
            _log.info(
                "scheduler.source_run_ok",
                source=name,
                inserted=inserted,
                skipped=skipped,
            )
            _stdlog.info(
                "scheduler.source_run_ok source=%s inserted=%d skipped=%d",
                name,
                inserted,
                skipped,
            )
            return (True, None)
        except Exception as exc:  # noqa: BLE001 - scheduler must not crash on one bad source
            err = repr(exc)[:2000]
            _log.error("scheduler.source_run_failed", source=name, error=err)
            _stdlog.error("scheduler.source_run_failed source=%s error=%s", name, err)
            return (False, err)

    # ------------------------------------------------------------------ iter
    def run_once(self) -> dict[str, str]:
        """Poll every due source exactly once. Returns per-source status map.

        The returned dict maps source name → 'ok' | 'skipped' | 'error:<msg>' —
        useful for tests to assert what happened without scraping logs.
        """
        from sqlalchemy import select

        from shared.db import session_scope
        from shared.models import SourceRegistry

        now = self.now_fn()
        # Fresh correlation id per iteration; every log line inherits it.
        cid = set_correlation_id()
        _log.info("scheduler.tick_start", correlation_id=cid, now=now.isoformat())

        # Snapshot due sources in a short session — we run outside the session
        # so long-running HTTP doesn't hold a DB connection.
        due_sources: list[dict[str, Any]] = []
        with session_scope(config=self.config) as session:
            rows = session.execute(
                select(SourceRegistry).where(SourceRegistry.enabled.is_(True))
            ).scalars().all()
            for row in rows:
                if self._is_due(row, now):
                    due_sources.append(
                        {
                            "id": row.id,
                            "name": row.name,
                            "poll_frequency_hours": row.poll_frequency_hours,
                        }
                    )

        result: dict[str, str] = {}
        for src in due_sources:
            # Reload row inside a fresh session so updates aren't stale.
            success, err = self._run_source(_ProxySource(src))
            self._record_result(src["id"], src["name"], success, err)
            result[src["name"]] = "ok" if success else f"error:{err}"

        _log.info(
            "scheduler.tick_end",
            correlation_id=cid,
            due_count=len(due_sources),
            outcomes=result,
        )
        return result

    def _record_result(
        self, source_id: int, name: str, success: bool, err: str | None
    ) -> None:
        """Update the registry row after a fetcher runs."""
        from shared.db import session_scope
        from shared.models import SourceRegistry

        now = self.now_fn()
        with session_scope(config=self.config) as session:
            row = session.get(SourceRegistry, source_id)
            if row is None:
                _log.warning(
                    "scheduler.record_result_row_missing",
                    source=name,
                    source_id=source_id,
                )
                return
            row.last_fetched_at = now
            if success:
                row.last_success_at = now
                row.last_error = None
            else:
                row.last_error = err

    # ---------------------------------------------------------------- forever
    def run_forever(self, max_iterations: int | None = None) -> None:
        """Loop, polling due sources every ``tick_seconds``.

        Parameters
        ----------
        max_iterations:
            If set, stop after this many ticks.  Primarily for tests; leave
            as ``None`` in production (which never exits normally — SIGTERM
            unwinds it).
        """
        iterations = 0
        _log.info(
            "scheduler.starting",
            tick_seconds=self.tick_seconds,
            fetchers=list(self.fetchers.keys()),
        )
        while True:
            self.run_once()
            iterations += 1
            if max_iterations is not None and iterations >= max_iterations:
                _log.info("scheduler.stopping_after_max_iterations", iterations=iterations)
                return
            self.sleep_fn(self.tick_seconds)


# Lightweight duck-typed row so _run_source can accept either an ORM instance
# or a plain dict-like without needing a live session.
class _ProxySource:
    __slots__ = ("_d",)

    def __init__(self, d: dict[str, Any]) -> None:
        self._d = d

    def __getattr__(self, key: str) -> Any:
        return self._d[key]


# ---------------------------------------------------------------------------
# Public factory
# ---------------------------------------------------------------------------


def build_scheduler(
    config: "Config | None" = None,
    fetchers: dict[str, FetcherFn] | None = None,
    tick_seconds: float = 60.0,
) -> Scheduler:
    """Convenience factory for production callers.

    Example
    -------
    >>> from worker.scheduler import build_scheduler
    >>> build_scheduler(tick_seconds=300).run_forever()
    """
    if config is None:
        from shared.config import Config as _Config

        config = _Config()
    return Scheduler(
        config=config,
        fetchers=fetchers if fetchers is not None else default_fetchers(),
        tick_seconds=tick_seconds,
    )


def main() -> int:
    """CLI entry point: ``python -m worker.scheduler``."""
    build_scheduler().run_forever()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
