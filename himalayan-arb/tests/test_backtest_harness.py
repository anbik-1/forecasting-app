"""Unit tests for :mod:`backtest.harness`.

Exercise point-in-time discipline, frozen-clock behaviour, single-event
happy path, DB persistence, and Layer B routing.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pandas as pd
import pytest
from freezegun import api as freezegun_api

from backtest.harness import BacktestHarness, PointInTimeViolationError
from backtest.scenarios import E7, E8, HISTORICAL_SHOCKS_V1, SMOKE_SCENARIO
from backtest.schemas import BacktestEvent, BacktestScenario


# --------------------------------------------------------------------------- #
# Helper: a tiny fake forecast_fn we can inspect                                #
# --------------------------------------------------------------------------- #


class _SpyForecast:
    """Spies on inputs and returns a canned direction."""

    def __init__(self, direction: str = "up") -> None:
        self.direction = direction
        self.calls: list[dict] = []

    def __call__(
        self,
        *,
        facts_df: pd.DataFrame,
        commodity: str,
        grade: str,
        horizon: str,
        now: datetime | None = None,
    ) -> "_ForecastReturn":
        # Capture inputs *at call time*.
        captured_now_inside = datetime.now(UTC)
        self.calls.append(
            {
                "facts_df": facts_df.copy(),
                "commodity": commodity,
                "grade": grade,
                "horizon": horizon,
                "now_arg": now,
                "now_inside": captured_now_inside,
            }
        )
        return _ForecastReturn(direction=self.direction)


class _ForecastReturn:
    def __init__(self, direction: str) -> None:
        self.direction = direction
        self.magnitude_band = "moderate"
        self.confidence = "medium"
        self.staleness_flag = False
        self.reasoning = "spy"


# --------------------------------------------------------------------------- #
# Point-in-time enforcement                                                    #
# --------------------------------------------------------------------------- #


def test_harness_uses_only_pre_event_facts() -> None:
    """No fact whose fetch_date >= event_date may reach forecast_fn."""
    spy = _SpyForecast(direction="up")
    harness = BacktestHarness()
    summary = harness.run_scenario(SMOKE_SCENARIO, forecast_fn=spy)

    assert len(spy.calls) == len(SMOKE_SCENARIO.events)

    for event, call in zip(SMOKE_SCENARIO.events, spy.calls, strict=True):
        df = call["facts_df"]
        assert not df.empty, f"spy got no facts for {event.event_id}"
        cutoff = datetime(
            event.event_date.year,
            event.event_date.month,
            event.event_date.day,
            tzinfo=UTC,
        )
        violations = df[df["fetch_datetime"] >= cutoff]
        assert violations.empty, (
            f"Event {event.event_id}: {len(violations)} fact(s) leaked past cutoff"
        )
    assert summary.total_events == len(SMOKE_SCENARIO.events)


def test_harness_raises_on_point_in_time_violation() -> None:
    """A synthetic event with a leaked future fact must fail-loud."""
    bad_event = BacktestEvent(
        event_id="BAD",
        name="synthetic bad event",
        commodity="ginger",
        grade="fresh",
        event_date=date(2020, 6, 1),
        expected_direction="down",
        expected_magnitude="moderate",
        actual_movement_pct=-0.3,
        horizon="2w",
        description="deliberately leaked",
        source_reference="test-only",
        pre_event_context_facts=[
            {
                # fetch_date on event_date itself → violation
                "commodity": "ginger",
                "grade": "fresh",
                "value_numeric": 100.0,
                "event_date": date(2020, 6, 1),
                "fetch_date": date(2020, 6, 1),
                "source_url": "test://",
                "source_tier": 3,
                "confidence": "medium",
            },
            {
                # fetch_date after event_date → violation
                "commodity": "ginger",
                "grade": "fresh",
                "value_numeric": 100.0,
                "event_date": date(2020, 6, 2),
                "fetch_date": date(2020, 6, 2),
                "source_url": "test://",
                "source_tier": 3,
                "confidence": "medium",
            },
        ],
    )
    scenario = BacktestScenario(
        scenario_id="bad_scenario",
        name="bad",
        events=[bad_event],
        point_in_time_data_cutoff=date(2021, 1, 1),
    )
    # Build a df manually (bypassing the scenario filter) to force the
    # assertion path.  The _facts_to_dataframe helper filters strictly-less
    # than the event date so we call the assertion directly.
    from backtest.harness import _facts_to_dataframe

    df = _facts_to_dataframe(bad_event.pre_event_context_facts, date(2021, 1, 1))
    # ``df`` still contains at least the fetch_date == event_date row when
    # cutoff is a later date.  Call the assertion with the tighter cutoff.
    with pytest.raises(PointInTimeViolationError):
        BacktestHarness._assert_point_in_time(df, bad_event.event_date, "BAD")


# --------------------------------------------------------------------------- #
# Frozen clock                                                                  #
# --------------------------------------------------------------------------- #


def test_harness_freezes_time_correctly() -> None:
    """Inside forecast_fn, datetime.now() must equal event_date - lead_time."""
    spy = _SpyForecast(direction="up")
    scenario = BacktestScenario(
        scenario_id="freeze_test",
        name="freeze",
        events=[E7],  # cardamom 2022-07-15 trough
        point_in_time_data_cutoff=date(2023, 1, 1),
    )
    BacktestHarness().run_scenario(scenario, forecast_fn=spy)

    assert len(spy.calls) == 1
    call = spy.calls[0]
    expected = datetime(
        E7.event_date.year,
        E7.event_date.month,
        E7.event_date.day,
        tzinfo=UTC,
    ) - timedelta(days=E7.lead_time_days)
    # freezegun replaces datetime.now, so what the engine sees is the frozen
    # instant.
    assert call["now_arg"] == expected
    assert call["now_inside"].date() == expected.date()


def test_freezegun_available() -> None:
    """Sanity: freezegun is importable in the test env."""
    assert freezegun_api is not None


# --------------------------------------------------------------------------- #
# Single-event / scenario end-to-end                                            #
# --------------------------------------------------------------------------- #


def test_harness_runs_single_event_scenario() -> None:
    """A one-event scenario returns a well-formed summary."""
    scenario = BacktestScenario(
        scenario_id="one_event",
        name="one",
        events=[E8],
        point_in_time_data_cutoff=date(2025, 12, 31),
    )
    spy = _SpyForecast(direction="up")
    summary = BacktestHarness().run_scenario(scenario, forecast_fn=spy)
    assert summary.total_events == 1
    assert 0.0 <= summary.hit_rate <= 1.0
    assert len(summary.results) == 1
    result = summary.results[0]
    assert result.event_id == "E8"
    assert result.predicted_direction == "up"


def test_harness_scores_full_scenario() -> None:
    """Full historical_shocks_v1 replay with a spy that always says up."""
    spy = _SpyForecast(direction="up")
    summary = BacktestHarness().run_scenario(
        HISTORICAL_SHOCKS_V1, forecast_fn=spy
    )
    assert summary.total_events == len(HISTORICAL_SHOCKS_V1.events)
    # Spy predicts up on every event.  Only up-events are hits.
    up_events = sum(
        1 for e in HISTORICAL_SHOCKS_V1.events if e.expected_direction == "up"
    )
    # Actual direction is derived from actual_movement_pct, which for our
    # up events is positive → 'up'.  Hits should match the count.
    assert summary.hits == up_events


# --------------------------------------------------------------------------- #
# Persistence                                                                   #
# --------------------------------------------------------------------------- #


def test_harness_persists_result_to_db(tmp_path) -> None:
    """Given a session_factory, harness writes backtest_runs + results rows."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from shared.db import session_scope
    from shared.models import Base, BacktestResultRow, BacktestRun

    db_url = f"sqlite:///{tmp_path / 'backtest.db'}"
    engine = create_engine(db_url, future=True)
    Base.metadata.create_all(engine)
    Factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)

    def _factory():
        return session_scope(engine=engine)

    spy = _SpyForecast(direction="up")
    harness = BacktestHarness(session_factory=_factory)
    summary = harness.run_scenario(SMOKE_SCENARIO, forecast_fn=spy)

    # Verify persistence
    with Factory() as session:
        runs = session.query(BacktestRun).all()
        assert len(runs) == 1
        run = runs[0]
        assert run.scenario_id == SMOKE_SCENARIO.scenario_id
        assert run.total_events == summary.total_events
        assert run.hits == summary.hits
        assert float(run.hit_rate) == summary.hit_rate
        assert run.layer_b_enabled is False

        rows = (
            session.query(BacktestResultRow)
            .filter(BacktestResultRow.run_id == run.id)
            .all()
        )
        assert len(rows) == summary.total_events
        for row in rows:
            assert row.event_id in {"E7", "E8"}
            assert row.predicted_direction == "up"


# --------------------------------------------------------------------------- #
# Layer B routing                                                               #
# --------------------------------------------------------------------------- #


def test_harness_scenario_with_layer_b_uses_mock_llm() -> None:
    """When layer_b_enabled=True, the Layer B hook is called."""
    from backtest import harness as harness_mod

    called: dict[str, int] = {"count": 0}

    original = harness_mod._apply_layer_b

    def _spy_layer_b(fc, event):
        called["count"] += 1
        return original(fc, event)

    harness_mod._apply_layer_b = _spy_layer_b  # type: ignore[assignment]
    try:
        spy = _SpyForecast(direction="up")
        summary = BacktestHarness().run_scenario(
            SMOKE_SCENARIO,
            forecast_fn=spy,
            layer_b_enabled=True,
        )
    finally:
        harness_mod._apply_layer_b = original  # type: ignore[assignment]

    assert called["count"] == len(SMOKE_SCENARIO.events)
    assert summary.layer_b_enabled is True


def test_harness_without_layer_b_does_not_call_hook() -> None:
    """When layer_b_enabled=False, the hook is NOT called."""
    from backtest import harness as harness_mod

    called: dict[str, int] = {"count": 0}
    original = harness_mod._apply_layer_b

    def _spy_layer_b(fc, event):
        called["count"] += 1
        return original(fc, event)

    harness_mod._apply_layer_b = _spy_layer_b  # type: ignore[assignment]
    try:
        BacktestHarness().run_scenario(
            SMOKE_SCENARIO,
            forecast_fn=_SpyForecast(direction="down"),
            layer_b_enabled=False,
        )
    finally:
        harness_mod._apply_layer_b = original  # type: ignore[assignment]

    assert called["count"] == 0
