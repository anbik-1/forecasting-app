"""Pydantic schemas for the backtest harness.

These models are the on-the-wire contract between:

* :mod:`backtest.scenarios` (event definitions)
* :mod:`backtest.harness` (replay + scoring driver)
* :mod:`backtest.report` (report generator)
* :mod:`shared.models.BacktestRun` / :mod:`shared.models.BacktestResult`
  (persistence rows — one-way projection from these Pydantic models).

Events (:class:`BacktestEvent`) are ``frozen=True`` because they represent
immutable historical fact; scenarios and results are mutable containers.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

# --------------------------------------------------------------------------- #
# Enumerated literals — mirrored from forecast.schemas but redeclared here to  #
# avoid a circular dependency (backtest depends on forecast, not the other    #
# way round).                                                                  #
# --------------------------------------------------------------------------- #

Direction = Literal["up", "down", "stable", "insufficient_signal"]
MagnitudeBand = Literal["slight", "moderate", "sharp"]
Confidence = Literal["low", "medium", "high"]


class BacktestEvent(BaseModel):
    """A single hand-compiled historical shock event.

    Frozen so scenario definitions cannot be mutated at runtime.  ``date``
    fields use plain :class:`datetime.date` (not tz-aware datetime) because
    the shocks are wall-clock market events, not UTC-instant events.

    ``pre_event_context_facts`` is a list of dicts (not full Pydantic
    models) so scenario authors can hand-write them concisely.  Each dict
    is a partial ``price_facts`` row seeded into the temp DB before the
    forecast is invoked.  See :func:`backtest.harness.BacktestHarness._seed_facts`
    for the required keys.
    """

    model_config = ConfigDict(frozen=True)

    event_id: str = Field(..., description="Stable identifier (e.g. 'E1').")
    name: str
    commodity: str = Field(..., description="Commodity string, e.g. 'ginger'.")
    grade: str = Field(..., description="Grade string, e.g. 'fresh'.")
    event_date: date
    expected_direction: Direction
    expected_magnitude: MagnitudeBand | None = None
    actual_movement_pct: float | None = Field(
        default=None,
        description="Observed % move (signed) attributable to this event.",
    )
    actual_days_to_move: int | None = Field(
        default=None,
        description="Days between event_date and the peak / trough it drove.",
    )
    horizon: Literal["1w", "2w"] = "2w"
    lead_time_days: int = Field(
        default=3,
        ge=0,
        description="How many days before event_date the clock is frozen.",
    )
    description: str
    source_reference: str = Field(
        ..., description="Citation into aidlc-docs/inception/research/01-market-analysis.md"
    )
    approximate: bool = Field(
        default=False,
        description="True if event_date or actual_movement_pct is our best-effort approximation.",
    )
    pre_event_context_facts: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Synthetic point-in-time facts to seed before replay.",
    )


class BacktestScenario(BaseModel):
    """A named collection of :class:`BacktestEvent` s replayed together."""

    scenario_id: str
    name: str
    events: list[BacktestEvent] = Field(default_factory=list)
    point_in_time_data_cutoff: date = Field(
        ..., description="Global upper bound on any fact fetch_date across the scenario."
    )
    description: str = ""


class BacktestResult(BaseModel):
    """Per-event scored outcome of a backtest run."""

    event_id: str
    predicted_direction: Direction
    predicted_magnitude: MagnitudeBand | None = None
    actual_direction: Direction
    actual_magnitude: MagnitudeBand | None = None
    hit: bool
    magnitude_match: Literal["exact", "partial", "miss", "n/a"] = "n/a"
    confidence_predicted: Confidence
    staleness_predicted: bool
    latency_days_to_signal: float | None = Field(
        default=None,
        description=(
            "Days between the frozen-clock forecast call and event_date. "
            "Positive = we anticipated; 0 = day-of; None = signal was insufficient."
        ),
    )
    reasoning: str = ""


class BacktestRunSummary(BaseModel):
    """Aggregate summary of a scenario run."""

    scenario_id: str
    run_at: datetime
    total_events: int
    hits: int
    hit_rate: float
    false_positives: int
    avg_latency_days: float | None
    results: list[BacktestResult] = Field(default_factory=list)
    model_version: str
    layer_b_enabled: bool = False
    magnitude_exact: int = 0
    magnitude_partial: int = 0
    per_commodity_hit_rate: dict[str, float] = Field(default_factory=dict)
    per_horizon_hit_rate: dict[str, float] = Field(default_factory=dict)
    correlation_id: str | None = None


__all__ = [
    "BacktestEvent",
    "BacktestResult",
    "BacktestRunSummary",
    "BacktestScenario",
    "Confidence",
    "Direction",
    "MagnitudeBand",
]
