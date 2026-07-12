"""Pydantic schemas for the forecast engine.

These models define the **output contract** of :func:`forecast.engine.forecast_price`
and the internal-debug contracts of Layers A (rules) and C (naive baseline).

All models are frozen (immutable) so downstream consumers can safely share
references without defensive copies.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# --------------------------------------------------------------------------- #
# Enumerated string literals — kept as Literal (not Enum) to keep the JSON     #
# representation stable and the models trivially serialisable.                 #
# --------------------------------------------------------------------------- #

Horizon = Literal["1w", "2w"]
Direction = Literal["up", "down", "stable", "insufficient_signal"]
MagnitudeBand = Literal["slight", "moderate", "sharp"]
Confidence = Literal["low", "medium", "high"]
RuleSignal = Literal["up", "down", "stable"]


class LayerAOutput(BaseModel):
    """Debug snapshot of Layer A (deterministic rule engine).

    Every numeric field is populated when the layer runs to completion.
    When Layer A short-circuits on RULE_SPARSE_DATA, numeric fields carry
    :data:`float('nan')` and ``rules_fired`` contains only
    ``["RULE_SPARSE_DATA"]``.
    """

    model_config = ConfigDict(frozen=True)

    rules_fired: list[str] = Field(default_factory=list)
    direction: Direction = "stable"
    magnitude_band: MagnitudeBand | None = None
    latest_price: float = float("nan")
    ma7: float = float("nan")
    ma14: float = float("nan")
    momentum_7d: float = float("nan")  # signed pct deviation: (latest-MA7)/MA7
    momentum_14d: float = float("nan")  # signed pct deviation: (latest-MA14)/MA14
    price_vs_ma7: float = float("nan")  # ratio: latest/MA7
    price_vs_ma14: float = float("nan")  # ratio: latest/MA14
    fact_count_trailing_21d: int = 0
    weighted_tier_score: float = 0.0
    tier_confidence: Confidence = "low"
    staleness_flag: bool = False
    days_since_latest_tier1_fact: int | None = None


class LayerCOutput(BaseModel):
    """Debug snapshot of Layer C (naive time-series baseline)."""

    model_config = ConfigDict(frozen=True)

    naive_direction: Direction = "stable"
    seasonal_naive_direction: Direction = "stable"
    latest_price: float = float("nan")
    ma7: float = float("nan")
    ma14: float = float("nan")
    seasonal_reference_price: float | None = None
    seasonal_lag_days: int = 7


class LayerBOutput(BaseModel):
    """Output of the U6 Layer B LLM Reasoning agent.

    Layer B consumes recent facts, the event calendar, and the Layer A
    rule-implied stance, then emits a narrative directional reasoning.  Its
    role in the engine is to CONFIRM (agreement → confidence bumped) or
    CHALLENGE (disagreement → confidence downgraded) Layer A — it does not
    override the rules-based direction.
    """

    model_config = ConfigDict(frozen=True)

    direction: Direction = "stable"
    magnitude_band: MagnitudeBand | None = None
    confidence: Confidence = "medium"
    reasoning: str = ""
    rules_referenced: list[str] = Field(default_factory=list)
    event_calendar_influence: str = ""
    model_version: str = "layer-b-v0.1"


class ForecastResult(BaseModel):
    """Public, frozen output of :func:`forecast.engine.forecast_price`.

    See ``forecast/engine.py`` for how each field is populated.  ``reasoning``
    is a human-readable string that MUST cite every rule that fired plus the
    Layer C outcome — this is the audit-trail requirement (FR-FCST-*).
    """

    model_config = ConfigDict(frozen=True)

    commodity: str
    grade: str
    horizon: Horizon
    direction: Direction
    magnitude_band: MagnitudeBand | None = None
    confidence: Confidence
    reasoning: str
    evidence_fact_ids: list[int] = Field(default_factory=list)
    layer_a_output: dict
    layer_c_output: dict
    layer_b_output: dict | None = None
    layers_agree: bool
    staleness_flag: bool
    model_version: str
    generated_at: datetime


__all__ = [
    "Confidence",
    "Direction",
    "ForecastResult",
    "Horizon",
    "LayerAOutput",
    "LayerBOutput",
    "LayerCOutput",
    "MagnitudeBand",
    "RuleSignal",
]
