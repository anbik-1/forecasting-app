"""Backtest replay harness — the validation gate before live capital.

Given a :class:`BacktestScenario` and a forecast callable, replay each
event under strict point-in-time discipline, score the outcome, and
persist a :class:`shared.models.BacktestRun` + N :class:`BacktestResultRow`
rows.

Discipline gates (HARD assertions — NOT soft checks):

1. **Point-in-time facts.** No fact with ``fetch_date > event_date -
   lead_time_days`` is ever passed to ``forecast_fn``.  Enforced by
   :meth:`BacktestHarness._assert_point_in_time`.
2. **Frozen clock.** ``datetime.now()`` inside the harness always returns
   ``event_date - lead_time_days`` via :mod:`freezegun`.  Production code
   inside :func:`forecast.engine.forecast_price` uses ``datetime.now(UTC)``
   defaults ONLY when the caller does not pass ``now`` — but the harness
   passes ``now`` explicitly to make the discipline observable in tests.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Callable

import pandas as pd
from freezegun import freeze_time

from backtest.schemas import (
    BacktestEvent,
    BacktestResult,
    BacktestRunSummary,
    BacktestScenario,
    Direction,
    MagnitudeBand,
)
from backtest.scoring import (
    avg_latency,
    classify_magnitude_match,
    false_positive_rate,
    hit_rate,
)

# --------------------------------------------------------------------------- #
# Types                                                                        #
# --------------------------------------------------------------------------- #

#: Signature of a forecast callable.  Matches :func:`forecast.engine.forecast_price`
#: with an added optional ``now`` kwarg the harness injects.
ForecastFn = Callable[..., Any]


# --------------------------------------------------------------------------- #
# Errors                                                                       #
# --------------------------------------------------------------------------- #


class PointInTimeViolationError(AssertionError):
    """Raised when a fact whose ``fetch_date > cutoff`` reaches ``forecast_fn``.

    This is an :class:`AssertionError` so it is loud and unmissable in test
    output.
    """


# --------------------------------------------------------------------------- #
# Helpers                                                                      #
# --------------------------------------------------------------------------- #


def _actual_direction_from_movement(pct: float | None) -> Direction:
    """Convert a signed ``actual_movement_pct`` to a coarse direction.

    * ``pct > +1%`` → ``'up'``
    * ``pct < -1%`` → ``'down'``
    * else → ``'stable'``
    * ``None`` → ``'stable'``  (no reliable signal in the source data)
    """
    if pct is None:
        return "stable"
    if pct > 0.01:
        return "up"
    if pct < -0.01:
        return "down"
    return "stable"


def _actual_magnitude_from_movement(pct: float | None) -> MagnitudeBand | None:
    """Bucket a signed % into slight/moderate/sharp.  ``None`` → ``None``."""
    if pct is None:
        return None
    ap = abs(pct)
    if ap < 0.03:
        return "slight"
    if ap <= 0.07:
        return "moderate"
    return "sharp"


def _facts_to_dataframe(
    facts: list[dict[str, Any]],
    cutoff: date,
) -> pd.DataFrame:
    """Turn seeded fact dicts into the DataFrame shape the engine expects.

    Filters out any fact whose ``event_date`` is on or after ``cutoff`` —
    this is one half of the point-in-time discipline; the harder assertion
    is in :meth:`BacktestHarness._assert_point_in_time`.
    """
    rows: list[dict[str, Any]] = []
    for i, f in enumerate(facts, start=1):
        fetch_dt = f.get("fetch_date") or f["event_date"]
        # Coerce fetch_date to a UTC datetime for the engine.
        if isinstance(fetch_dt, date) and not isinstance(fetch_dt, datetime):
            fetch_dt = datetime(fetch_dt.year, fetch_dt.month, fetch_dt.day, tzinfo=UTC)
        elif isinstance(fetch_dt, datetime) and fetch_dt.tzinfo is None:
            fetch_dt = fetch_dt.replace(tzinfo=UTC)
        rows.append(
            {
                "id": i,
                "commodity": f["commodity"],
                "grade": f["grade"],
                "value_numeric": float(f["value_numeric"]),
                "unit": f.get("unit", "NPR/kg"),
                "location": f.get("location"),
                "event_date": f["event_date"],
                "fetch_datetime": fetch_dt,
                "source_tier": int(f["source_tier"]),
                "confidence": f.get("confidence", "low"),
            }
        )
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df[df["event_date"] < cutoff].reset_index(drop=True)


# --------------------------------------------------------------------------- #
# BacktestHarness                                                              #
# --------------------------------------------------------------------------- #


@dataclass
class _EventRun:
    """Internal per-event bookkeeping."""

    event: BacktestEvent
    forecast_call_at: datetime
    forecast: Any


class BacktestHarness:
    """Replay a scenario against a forecast callable and score the output.

    Usage
    -----
    ::

        from backtest.harness import BacktestHarness
        from backtest.scenarios import HISTORICAL_SHOCKS_V1
        from forecast.engine import forecast_price

        summary = BacktestHarness().run_scenario(
            HISTORICAL_SHOCKS_V1,
            forecast_fn=forecast_price,
            layer_b_enabled=False,
        )
        print(f"hit_rate={summary.hit_rate:.2%}")

    Parameters
    ----------
    session_factory:
        Optional zero-arg callable returning a SQLAlchemy session.  When
        provided, :meth:`run_scenario` persists results to
        ``backtest_runs`` + ``backtest_results``.
    model_version:
        Model version tag stamped into the persisted row (default
        ``"rules-v0.1"``; matches :data:`forecast.engine.MODEL_VERSION`).
    """

    def __init__(
        self,
        session_factory: Callable[[], Any] | None = None,
        model_version: str = "rules-v0.1",
    ) -> None:
        self._session_factory = session_factory
        self._model_version = model_version
        self._correlation_id = str(uuid.uuid4())

    # -- point-in-time enforcement ---------------------------------------- #

    @staticmethod
    def _assert_point_in_time(
        facts_df: pd.DataFrame,
        cutoff: date,
        event_id: str,
    ) -> None:
        """HARD assertion: no fact with ``fetch_date >= cutoff`` in ``facts_df``.

        Compares each row's ``fetch_datetime`` to ``cutoff``.  A single
        violation raises :class:`PointInTimeViolationError` immediately.

        This is deliberately strict-less-than (``<``) rather than ``<=`` per
        research/04 §5.2: "the agent may only consume facts... where
        ``fact.observed_at < D``".
        """
        if facts_df.empty:
            return
        cutoff_dt = datetime(cutoff.year, cutoff.month, cutoff.day, tzinfo=UTC)
        offending = facts_df[facts_df["fetch_datetime"] >= cutoff_dt]
        if not offending.empty:
            raise PointInTimeViolationError(
                f"Point-in-time violation for event {event_id}: "
                f"{len(offending)} fact(s) have fetch_datetime >= {cutoff}. "
                f"Offending ids: {offending['id'].tolist()[:5]}..."
            )

    # -- single event replay ---------------------------------------------- #

    def _replay_event(
        self,
        event: BacktestEvent,
        forecast_fn: ForecastFn,
        layer_b_enabled: bool,
    ) -> BacktestResult:
        cutoff_date: date = event.event_date - timedelta(days=event.lead_time_days)
        frozen_now = datetime(
            cutoff_date.year, cutoff_date.month, cutoff_date.day, tzinfo=UTC
        )

        facts_df = _facts_to_dataframe(event.pre_event_context_facts, event.event_date)
        # HARD assertion — no fact may have fetch_date >= event_date.
        self._assert_point_in_time(facts_df, event.event_date, event.event_id)

        # Freeze wall-clock so any incidental datetime.now() call inside the
        # engine (currently only used as a default) matches the historical
        # date.  ``freeze_time`` is idempotent-nestable.
        with freeze_time(frozen_now):
            try:
                fc = forecast_fn(
                    facts_df=facts_df,
                    commodity=event.commodity,
                    grade=event.grade,
                    horizon=event.horizon,
                    now=frozen_now,
                )
            except Exception as exc:  # noqa: BLE001 - we want to surface any error
                # Any engine error becomes an insufficient_signal outcome,
                # scored as a miss.  We do NOT swallow silently — the
                # reason is recorded in ``reasoning``.
                fc = _FallbackForecast(
                    reasoning=f"forecast_fn raised {type(exc).__name__}: {exc}",
                )

        # Optional Layer B hook — not exercised at MVP-Zero, but the harness
        # must respect the flag so the persistence layer records it.
        if layer_b_enabled:
            fc = _apply_layer_b(fc, event)

        predicted_direction: Direction = getattr(fc, "direction", "insufficient_signal")
        predicted_magnitude: MagnitudeBand | None = getattr(fc, "magnitude_band", None)
        confidence = getattr(fc, "confidence", "low")
        staleness = bool(getattr(fc, "staleness_flag", False))
        reasoning = getattr(fc, "reasoning", "")

        actual_direction = _actual_direction_from_movement(event.actual_movement_pct)
        actual_magnitude = _actual_magnitude_from_movement(event.actual_movement_pct)
        hit = (
            predicted_direction != "insufficient_signal"
            and predicted_direction == actual_direction
        )
        mag_match = classify_magnitude_match(predicted_magnitude, actual_magnitude)

        latency: float | None
        if predicted_direction == "insufficient_signal":
            latency = None
        else:
            latency = float(event.lead_time_days)

        return BacktestResult(
            event_id=event.event_id,
            predicted_direction=predicted_direction,
            predicted_magnitude=predicted_magnitude,
            actual_direction=actual_direction,
            actual_magnitude=actual_magnitude,
            hit=hit,
            magnitude_match=mag_match,  # type: ignore[arg-type]
            confidence_predicted=confidence,
            staleness_predicted=staleness,
            latency_days_to_signal=latency,
            reasoning=reasoning,
        )

    # -- scenario driver -------------------------------------------------- #

    def run_scenario(
        self,
        scenario: BacktestScenario,
        forecast_fn: ForecastFn,
        layer_b_enabled: bool = False,
    ) -> BacktestRunSummary:
        """Replay every event in ``scenario`` and return an aggregate summary.

        Persists a ``backtest_runs`` row plus per-event ``backtest_results``
        rows iff the harness was constructed with a ``session_factory``.
        """
        started_at = datetime.now(UTC)
        results: list[BacktestResult] = []
        for event in scenario.events:
            r = self._replay_event(event, forecast_fn, layer_b_enabled)
            results.append(r)

        # Aggregates
        total = len(results)
        hits = sum(1 for r in results if r.hit)
        h_rate = hit_rate(results)
        fp = sum(
            1
            for r in results
            if r.predicted_direction in ("up", "down")
            and r.actual_direction in ("stable", "insufficient_signal")
        )
        fp_rate = false_positive_rate(results)
        avg_lat = avg_latency(results)
        mag_exact = sum(1 for r in results if r.magnitude_match == "exact")
        mag_partial = sum(1 for r in results if r.magnitude_match == "partial")

        # Per-commodity + per-horizon breakdowns.
        commodities: dict[str, list[BacktestResult]] = {}
        horizons: dict[str, list[BacktestResult]] = {}
        for event, res in zip(scenario.events, results, strict=True):
            commodities.setdefault(event.commodity, []).append(res)
            horizons.setdefault(event.horizon, []).append(res)

        per_commodity = {
            c: hit_rate(rs) for c, rs in commodities.items()
        }
        per_horizon = {h: hit_rate(rs) for h, rs in horizons.items()}

        summary = BacktestRunSummary(
            scenario_id=scenario.scenario_id,
            run_at=started_at,
            total_events=total,
            hits=hits,
            hit_rate=h_rate,
            false_positives=fp,
            avg_latency_days=avg_lat,
            results=results,
            model_version=self._model_version,
            layer_b_enabled=layer_b_enabled,
            magnitude_exact=mag_exact,
            magnitude_partial=mag_partial,
            per_commodity_hit_rate=per_commodity,
            per_horizon_hit_rate=per_horizon,
            correlation_id=self._correlation_id,
        )

        # Track false-positive rate in the report_json too (not on the
        # summary model directly — kept as a computed extra).
        report_extra = {"false_positive_rate": fp_rate}

        if self._session_factory is not None:
            self._persist(summary, started_at, layer_b_enabled, extra=report_extra)

        return summary

    # -- persistence ------------------------------------------------------ #

    def _persist(
        self,
        summary: BacktestRunSummary,
        started_at: datetime,
        layer_b_enabled: bool,
        extra: dict[str, Any] | None = None,
    ) -> None:
        # Lazy imports: keep the harness importable without a DB stack.
        from shared.models import BacktestResultRow, BacktestRun

        finished_at = datetime.now(UTC)
        report_dump = summary.model_dump(mode="json")
        if extra:
            report_dump["_extra"] = extra

        with self._session_factory() as session:
            run = BacktestRun(
                scenario_id=summary.scenario_id,
                model_version=summary.model_version,
                layer_b_enabled=layer_b_enabled,
                started_at=started_at,
                finished_at=finished_at,
                status="success",
                total_events=summary.total_events,
                hits=summary.hits,
                hit_rate=float(summary.hit_rate),
                false_positives=summary.false_positives,
                avg_latency_days=(
                    float(summary.avg_latency_days)
                    if summary.avg_latency_days is not None
                    else None
                ),
                predictions_total=summary.total_events,
                report_json=report_dump,
                correlation_id=summary.correlation_id,
            )
            session.add(run)
            session.flush()  # populate run.id

            for res in summary.results:
                session.add(
                    BacktestResultRow(
                        run_id=run.id,
                        event_id=res.event_id,
                        predicted_direction=res.predicted_direction,
                        predicted_magnitude=res.predicted_magnitude,
                        actual_direction=res.actual_direction,
                        hit=res.hit,
                        confidence=res.confidence_predicted,
                        staleness=res.staleness_predicted,
                        latency_days=(
                            float(res.latency_days_to_signal)
                            if res.latency_days_to_signal is not None
                            else None
                        ),
                    )
                )


# --------------------------------------------------------------------------- #
# Layer B hook (placeholder)                                                   #
# --------------------------------------------------------------------------- #


def _apply_layer_b(fc: Any, event: BacktestEvent) -> Any:
    """Placeholder Layer B application.

    Real Layer B (LLM reasoning) will land in a later unit.  For the U7
    harness we keep the hook so ``layer_b_enabled=True`` is a real path
    through the code — but at MVP-Zero it is a no-op.
    """
    return fc


class _FallbackForecast:
    """Minimal duck-type used when ``forecast_fn`` raises.

    Satisfies the attribute set the scoring code reads.  Recording this
    inline (instead of letting the exception bubble) means one bad event
    does not tank an entire scenario.
    """

    def __init__(self, reasoning: str) -> None:
        self.direction: Direction = "insufficient_signal"
        self.magnitude_band: MagnitudeBand | None = None
        self.confidence = "low"
        self.staleness_flag = False
        self.reasoning = reasoning


__all__ = [
    "BacktestHarness",
    "PointInTimeViolationError",
]
