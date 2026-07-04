"""Tests for :mod:`worker.scheduler`.

Uses:
  * a fresh tmp SQLite DB (via the shared ``integration_db`` pattern from
    tests/test_integration.py — but self-contained here);
  * monkey-patched fetchers so no HTTP is ever attempted;
  * an injected ``now_fn`` fake clock so due-source math is deterministic;
  * an injected no-op ``sleep_fn`` so ``run_forever(max_iterations=N)`` is
    instantaneous.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from shared.config import Config


# ---------------------------------------------------------------------------
# Fresh DB per test
# ---------------------------------------------------------------------------


@pytest.fixture
def scheduler_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Bootstrap a fresh SQLite + schema + seed for scheduler tests."""
    from shared.db import dispose_all_engines, get_engine, init_schema, session_scope
    from shared.seed_data import SEED_ALL

    db_path = tmp_path / "scheduler.db"
    url = f"sqlite:///{db_path}"
    monkeypatch.setenv("DB_URL", url)
    monkeypatch.setenv("ENVIRONMENT", "local")
    dispose_all_engines()

    cfg = Config()
    engine = get_engine(cfg)
    init_schema(engine)
    with session_scope(config=cfg) as session:
        SEED_ALL(session)

    yield cfg
    dispose_all_engines()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class _FakeClock:
    """Monotonic fake clock for tests; call bump() to advance."""

    def __init__(self, start: datetime) -> None:
        self._now = start

    def now(self) -> datetime:
        return self._now

    def bump(self, hours: float = 0.0) -> None:
        self._now = self._now + timedelta(hours=hours)


def _fetcher_result_ok(inserted: int = 3, skipped: int = 0):
    async def _run(config: Config):
        return (inserted, skipped)

    return _run


def _fetcher_raises(exc: Exception):
    async def _run(config: Config):
        raise exc

    return _run


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestSchedulerDueLogic:
    def test_source_with_no_last_fetched_is_due(self, scheduler_db: Config) -> None:
        from worker.scheduler import Scheduler

        # All seed sources have last_fetched_at=None, so all four should be due.
        clock = _FakeClock(datetime(2026, 7, 4, tzinfo=UTC))
        fetchers = {
            "Spices Board India — Large Cardamom Daily Prices": _fetcher_result_ok(2, 0),
            "Agmarknet (data.gov.in) — Ginger Daily Prices": _fetcher_result_ok(3, 1),
            "Kathmandu Post — RSS Commodity Mentions": _fetcher_result_ok(1, 0),
            "Kalimati Wholesale Market — Ginger Rates": _fetcher_result_ok(2, 2),
        }
        sched = Scheduler(
            config=scheduler_db,
            fetchers=fetchers,
            tick_seconds=0.0,
            now_fn=clock.now,
            sleep_fn=lambda _s: None,
        )
        result = sched.run_once()
        assert result == {name: "ok" for name in fetchers}

    def test_source_within_polling_window_is_skipped(
        self, scheduler_db: Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """After a successful run, the next tick must NOT re-run the source."""
        from worker.scheduler import Scheduler

        clock = _FakeClock(datetime(2026, 7, 4, tzinfo=UTC))
        call_counts: dict[str, int] = {}

        def make_counter(name: str):
            async def _run(config: Config):
                call_counts[name] = call_counts.get(name, 0) + 1
                return (1, 0)

            return _run

        source_names = [
            "Spices Board India — Large Cardamom Daily Prices",
            "Agmarknet (data.gov.in) — Ginger Daily Prices",
            "Kathmandu Post — RSS Commodity Mentions",
            "Kalimati Wholesale Market — Ginger Rates",
        ]
        fetchers = {n: make_counter(n) for n in source_names}

        sched = Scheduler(
            config=scheduler_db,
            fetchers=fetchers,
            tick_seconds=0.0,
            now_fn=clock.now,
            sleep_fn=lambda _s: None,
        )

        # First tick: every source runs.
        sched.run_once()
        assert all(call_counts[n] == 1 for n in source_names)

        # Advance 1 minute — no source is due yet (all have 6h or 24h windows).
        clock.bump(hours=1 / 60.0)
        sched.run_once()
        assert all(call_counts[n] == 1 for n in source_names)

        # Advance 7 hours — only Kathmandu Post (6h window) is due again.
        clock.bump(hours=7.0)
        sched.run_once()
        assert call_counts["Kathmandu Post — RSS Commodity Mentions"] == 2
        assert call_counts["Spices Board India — Large Cardamom Daily Prices"] == 1
        assert call_counts["Agmarknet (data.gov.in) — Ginger Daily Prices"] == 1
        assert call_counts["Kalimati Wholesale Market — Ginger Rates"] == 1

        # Advance 24 hours more — every source is due again.
        clock.bump(hours=24.0)
        sched.run_once()
        assert all(call_counts[n] >= 2 for n in source_names)


class TestSchedulerRegistryUpdates:
    def test_success_updates_last_fetched_and_success(self, scheduler_db: Config) -> None:
        from sqlalchemy import select

        from shared.db import session_scope
        from shared.models import SourceRegistry
        from shared.seed_data import SPICES_BOARD_SOURCE_NAME
        from worker.scheduler import Scheduler

        clock = _FakeClock(datetime(2026, 7, 4, 10, tzinfo=UTC))
        sched = Scheduler(
            config=scheduler_db,
            fetchers={
                SPICES_BOARD_SOURCE_NAME: _fetcher_result_ok(5, 1),
            },
            tick_seconds=0.0,
            now_fn=clock.now,
            sleep_fn=lambda _s: None,
        )
        # Disable all other sources so we don't hit "unknown source" for them.
        with session_scope(config=scheduler_db) as session:
            for row in session.execute(select(SourceRegistry)).scalars():
                if row.name != SPICES_BOARD_SOURCE_NAME:
                    row.enabled = False

        result = sched.run_once()
        assert result == {SPICES_BOARD_SOURCE_NAME: "ok"}

        with session_scope(config=scheduler_db) as session:
            row = session.execute(
                select(SourceRegistry).where(
                    SourceRegistry.name == SPICES_BOARD_SOURCE_NAME
                )
            ).scalar_one()
            assert row.last_fetched_at is not None
            assert row.last_success_at is not None
            assert row.last_error is None

    def test_failure_records_last_error_but_updates_last_fetched(
        self, scheduler_db: Config
    ) -> None:
        from sqlalchemy import select

        from shared.db import session_scope
        from shared.models import SourceRegistry
        from shared.seed_data import AGMARKNET_SOURCE_NAME
        from worker.scheduler import Scheduler

        clock = _FakeClock(datetime(2026, 7, 4, tzinfo=UTC))
        sched = Scheduler(
            config=scheduler_db,
            fetchers={
                AGMARKNET_SOURCE_NAME: _fetcher_raises(RuntimeError("boom")),
            },
            tick_seconds=0.0,
            now_fn=clock.now,
            sleep_fn=lambda _s: None,
        )
        # Only Agmarknet.
        with session_scope(config=scheduler_db) as session:
            for row in session.execute(select(SourceRegistry)).scalars():
                if row.name != AGMARKNET_SOURCE_NAME:
                    row.enabled = False

        result = sched.run_once()
        assert AGMARKNET_SOURCE_NAME in result
        assert result[AGMARKNET_SOURCE_NAME].startswith("error:")

        with session_scope(config=scheduler_db) as session:
            row = session.execute(
                select(SourceRegistry).where(
                    SourceRegistry.name == AGMARKNET_SOURCE_NAME
                )
            ).scalar_one()
            assert row.last_fetched_at is not None
            # last_success_at NOT bumped on failure.
            assert row.last_success_at is None
            assert row.last_error is not None
            assert "boom" in row.last_error


class TestSchedulerResilience:
    def test_one_bad_source_does_not_stall_others(self, scheduler_db: Config) -> None:
        """If Agmarknet raises, the other sources still get a chance to run."""
        from sqlalchemy import select

        from shared.db import session_scope
        from shared.models import SourceRegistry
        from shared.seed_data import (
            AGMARKNET_SOURCE_NAME,
            KATHMANDU_POST_SOURCE_NAME,
            SPICES_BOARD_SOURCE_NAME,
        )
        from worker.scheduler import Scheduler

        clock = _FakeClock(datetime(2026, 7, 4, tzinfo=UTC))
        sched = Scheduler(
            config=scheduler_db,
            fetchers={
                SPICES_BOARD_SOURCE_NAME: _fetcher_result_ok(2, 0),
                AGMARKNET_SOURCE_NAME: _fetcher_raises(RuntimeError("agmarknet down")),
                KATHMANDU_POST_SOURCE_NAME: _fetcher_result_ok(1, 0),
            },
            tick_seconds=0.0,
            now_fn=clock.now,
            sleep_fn=lambda _s: None,
        )
        # Disable the fourth (Kalimati) so we only exercise the three above.
        with session_scope(config=scheduler_db) as session:
            for row in session.execute(select(SourceRegistry)).scalars():
                if row.name not in {
                    SPICES_BOARD_SOURCE_NAME,
                    AGMARKNET_SOURCE_NAME,
                    KATHMANDU_POST_SOURCE_NAME,
                }:
                    row.enabled = False

        result = sched.run_once()
        assert result[SPICES_BOARD_SOURCE_NAME] == "ok"
        assert result[KATHMANDU_POST_SOURCE_NAME] == "ok"
        assert result[AGMARKNET_SOURCE_NAME].startswith("error:")

    def test_unknown_source_recorded_as_error(self, scheduler_db: Config) -> None:
        """A source with no registered fetcher is a soft error, not a crash."""
        from sqlalchemy import select

        from shared.db import session_scope
        from shared.models import SourceRegistry
        from shared.seed_data import SPICES_BOARD_SOURCE_NAME
        from worker.scheduler import Scheduler

        clock = _FakeClock(datetime(2026, 7, 4, tzinfo=UTC))
        # Empty fetcher map — every source is "unknown".
        sched = Scheduler(
            config=scheduler_db,
            fetchers={},
            tick_seconds=0.0,
            now_fn=clock.now,
            sleep_fn=lambda _s: None,
        )
        # Just Spices Board enabled.
        with session_scope(config=scheduler_db) as session:
            for row in session.execute(select(SourceRegistry)).scalars():
                if row.name != SPICES_BOARD_SOURCE_NAME:
                    row.enabled = False

        result = sched.run_once()
        assert SPICES_BOARD_SOURCE_NAME in result
        assert result[SPICES_BOARD_SOURCE_NAME].startswith("error:")


class TestSchedulerRunForever:
    def test_run_forever_stops_after_max_iterations(self, scheduler_db: Config) -> None:
        from sqlalchemy import select

        from shared.db import session_scope
        from shared.models import SourceRegistry
        from shared.seed_data import SPICES_BOARD_SOURCE_NAME
        from worker.scheduler import Scheduler

        clock = _FakeClock(datetime(2026, 7, 4, tzinfo=UTC))
        call_count = {"n": 0}

        async def counting_fetcher(config: Config):
            call_count["n"] += 1
            return (1, 0)

        # Use sleep_fn as the "advance clock between ticks" hook so the
        # source becomes due on every subsequent iteration.  Spices Board
        # has a 24h window; we advance 25h between ticks to guarantee.
        def sleep_and_advance(_seconds: float) -> None:
            clock.bump(hours=25.0)

        sched = Scheduler(
            config=scheduler_db,
            fetchers={SPICES_BOARD_SOURCE_NAME: counting_fetcher},
            tick_seconds=0.0,
            now_fn=clock.now,
            sleep_fn=sleep_and_advance,
        )
        with session_scope(config=scheduler_db) as session:
            for row in session.execute(select(SourceRegistry)).scalars():
                if row.name != SPICES_BOARD_SOURCE_NAME:
                    row.enabled = False

        sched.run_forever(max_iterations=3)
        # 3 iterations; every tick's clock is past the previous last_fetched
        # window, so every tick calls the fetcher once.
        assert call_count["n"] == 3


class TestSchedulerDefaults:
    def test_default_fetchers_covers_all_seeded_sources(self) -> None:
        """Every source name we seed must have a fetcher wired in."""
        from shared.seed_data import (
            AGMARKNET_SOURCE_NAME,
            KALIMATI_SOURCE_NAME,
            KATHMANDU_POST_SOURCE_NAME,
            SPICES_BOARD_SOURCE_NAME,
        )
        from worker.scheduler import default_fetchers

        registry = default_fetchers()
        for name in (
            SPICES_BOARD_SOURCE_NAME,
            AGMARKNET_SOURCE_NAME,
            KATHMANDU_POST_SOURCE_NAME,
            KALIMATI_SOURCE_NAME,
        ):
            assert name in registry, f"missing default fetcher for {name!r}"
