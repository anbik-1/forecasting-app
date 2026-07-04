"""Forecast engine — orchestrates Layer A + Layer C and emits a
:class:`ForecastResult`.

The engine is a pure function of its inputs.  No DB, no HTTP, no clocks
except the caller-supplied ``now`` (defaults to
:func:`datetime.now(timezone.utc)`).
"""

from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from forecast.baseline import LAYER_C_VERSION, run_layer_c
from forecast.rules import LAYER_A_VERSION, run_layer_a
from forecast.schemas import (
    Confidence,
    Direction,
    ForecastResult,
    Horizon,
    LayerAOutput,
    LayerCOutput,
)
from shared.exceptions import ForecastError

#: Combined model version tag reported in :class:`ForecastResult`.  Since
#: Layer A and Layer C ship together at MVP-Zero, we surface one version.
MODEL_VERSION: str = "rules-v0.1"

#: Valid horizon strings.
VALID_HORIZONS: frozenset[str] = frozenset({"1w", "2w"})

#: Required DataFrame columns per the shared input contract.
REQUIRED_COLUMNS: tuple[str, ...] = (
    "id",
    "commodity",
    "grade",
    "value_numeric",
    "unit",
    "location",
    "event_date",
    "fetch_datetime",
    "source_tier",
    "confidence",
)

#: Ordered confidence ladder used when downgrading on layer disagreement.
_CONFIDENCE_LADDER: tuple[Confidence, ...] = ("low", "medium", "high")


def _downgrade_confidence(current: Confidence) -> Confidence:
    """Return the next-lower confidence.  ``low`` is the floor."""
    idx = _CONFIDENCE_LADDER.index(current)
    return _CONFIDENCE_LADDER[max(0, idx - 1)]


def _validate_inputs(
    facts_df: pd.DataFrame, commodity: str, grade: str, horizon: str
) -> None:
    """Raise :class:`ForecastError` if any input is malformed."""
    if not isinstance(facts_df, pd.DataFrame):
        raise ForecastError(
            "facts_df must be a pandas.DataFrame",
            context={"got_type": type(facts_df).__name__},
        )
    missing = [c for c in REQUIRED_COLUMNS if c not in facts_df.columns]
    if missing:
        raise ForecastError(
            "facts_df is missing required columns",
            context={"missing": missing, "required": list(REQUIRED_COLUMNS)},
        )
    if not commodity or not isinstance(commodity, str):
        raise ForecastError(
            "commodity must be a non-empty string",
            context={"commodity": repr(commodity)},
        )
    if not grade or not isinstance(grade, str):
        raise ForecastError(
            "grade must be a non-empty string", context={"grade": repr(grade)}
        )
    if horizon not in VALID_HORIZONS:
        raise ForecastError(
            "horizon must be one of the supported values",
            context={"horizon": horizon, "valid": sorted(VALID_HORIZONS)},
        )


def _pct(value: float) -> str:
    """Render a signed fractional deviation as a percent string with sign."""
    return f"{value * 100:+.2f}%"


def _build_reasoning(
    commodity: str,
    grade: str,
    horizon: str,
    layer_a: LayerAOutput,
    layer_c: LayerCOutput,
    final_direction: Direction,
    final_confidence: Confidence,
    layers_agree: bool,
) -> str:
    """Assemble a human-readable audit trail citing every rule that fired."""
    parts: list[str] = []
    parts.append(f"[{commodity}/{grade} @ {horizon}] direction={final_direction}.")

    if final_direction == "insufficient_signal":
        parts.append(
            "RULE_SPARSE_DATA fired: "
            f"only {layer_a.fact_count_trailing_21d} facts in trailing 21 days "
            "(need >= 5). Refusing to emit a directional call."
        )
    else:
        parts.append(
            "Layer A (rules): "
            f"latest={layer_a.latest_price:.2f}, "
            f"MA7={layer_a.ma7:.2f} ({_pct(layer_a.momentum_7d)} dev), "
            f"MA14={layer_a.ma14:.2f} ({_pct(layer_a.momentum_14d)} dev)."
        )
        parts.append("Rules fired: " + ", ".join(layer_a.rules_fired) + ".")
        if layer_a.magnitude_band is not None:
            parts.append(f"Magnitude band = {layer_a.magnitude_band}.")

        seasonal_ref = layer_c.seasonal_reference_price
        seasonal_ref_txt = (
            f"{seasonal_ref:.2f}" if seasonal_ref is not None else "n/a"
        )
        parts.append(
            "Layer C (naive): "
            f"naive_dir={layer_c.naive_direction}, "
            f"seasonal_dir={layer_c.seasonal_naive_direction} "
            f"(reference {layer_c.seasonal_lag_days}d ago = {seasonal_ref_txt})."
        )
        parts.append(
            "Layers agree." if layers_agree else "Layers DISAGREE — confidence downgraded."
        )

    parts.append(
        "Confidence: "
        f"{final_confidence} "
        f"(tier-weighted score={layer_a.weighted_tier_score:.2f}, "
        f"{layer_a.fact_count_trailing_21d} facts trailing-21d)."
    )
    if layer_a.staleness_flag:
        age = layer_a.days_since_latest_tier1_fact
        age_txt = f"{age}d" if age is not None else "no Tier-1 facts"
        parts.append(f"RULE_TIER1_FRESHNESS: STALE (latest Tier-1 = {age_txt}).")
    else:
        age = layer_a.days_since_latest_tier1_fact
        parts.append(
            f"No staleness (latest Tier-1 fact {age}d old)."
            if age is not None
            else "No staleness."
        )
    return " ".join(parts)


def forecast_price(
    facts_df: pd.DataFrame,
    commodity: str,
    grade: str,
    horizon: str,
    now: datetime | None = None,
) -> ForecastResult:
    """Produce a directional forecast for ``(commodity, grade, horizon)``.

    Parameters
    ----------
    facts_df:
        DataFrame with the ``price_facts`` MVP-Zero columns (see
        :data:`REQUIRED_COLUMNS`).  MUST contain rows for the requested
        commodity/grade.
    commodity, grade:
        Filters applied to ``facts_df``.
    horizon:
        One of ``'1w'`` or ``'2w'``.
    now:
        Optional UTC "now" — inject in tests to freeze staleness/sparse-data
        computations.  Defaults to :func:`datetime.now(timezone.utc)`.

    Returns
    -------
    ForecastResult
        Immutable Pydantic model.  See :class:`forecast.schemas.ForecastResult`.

    Raises
    ------
    ForecastError
        On invalid inputs or unrecoverable internal errors.
    """
    _validate_inputs(facts_df, commodity, grade, horizon)
    if now is None:
        now = datetime.now(timezone.utc)

    # Filter once, upfront, to isolate the (commodity, grade) slice.
    slice_df = facts_df[
        (facts_df["commodity"] == commodity) & (facts_df["grade"] == grade)
    ].copy()
    if slice_df.empty:
        raise ForecastError(
            "No facts found for requested commodity/grade",
            context={"commodity": commodity, "grade": grade},
        )

    layer_a: LayerAOutput = run_layer_a(facts_df, commodity, grade, horizon, now=now)
    layer_c: LayerCOutput = run_layer_c(facts_df, commodity, grade, horizon)

    # ---- Reconciliation ------------------------------------------------- #
    final_direction: Direction
    final_confidence: Confidence
    layers_agree: bool
    magnitude_band = layer_a.magnitude_band

    if layer_a.direction == "insufficient_signal":
        final_direction = "insufficient_signal"
        final_confidence = "low"
        layers_agree = False  # cannot agree if we refuse to call
        magnitude_band = None
    else:
        # Compare against seasonal_naive (horizon-aware) preferentially, then
        # fall back to naive.  This makes Layer C actually horizon-sensitive.
        c_direction: Direction = (
            layer_c.seasonal_naive_direction
            if layer_c.seasonal_reference_price is not None
            else layer_c.naive_direction
        )
        final_direction = layer_a.direction  # rules dominate
        layers_agree = layer_a.direction == c_direction
        final_confidence = layer_a.tier_confidence
        if not layers_agree:
            final_confidence = _downgrade_confidence(final_confidence)

    evidence_fact_ids = [int(x) for x in slice_df["id"].tolist()]

    reasoning = _build_reasoning(
        commodity=commodity,
        grade=grade,
        horizon=horizon,
        layer_a=layer_a,
        layer_c=layer_c,
        final_direction=final_direction,
        final_confidence=final_confidence,
        layers_agree=layers_agree,
    )

    # ``horizon`` is validated above; the cast satisfies the Literal type.
    horizon_lit: Horizon = "1w" if horizon == "1w" else "2w"

    return ForecastResult(
        commodity=commodity,
        grade=grade,
        horizon=horizon_lit,
        direction=final_direction,
        magnitude_band=magnitude_band,
        confidence=final_confidence,
        reasoning=reasoning,
        evidence_fact_ids=evidence_fact_ids,
        layer_a_output=layer_a.model_dump(),
        layer_c_output=layer_c.model_dump(),
        layers_agree=layers_agree,
        staleness_flag=layer_a.staleness_flag,
        model_version=MODEL_VERSION,
        generated_at=now,
    )


__all__ = [
    "LAYER_A_VERSION",
    "LAYER_C_VERSION",
    "MODEL_VERSION",
    "REQUIRED_COLUMNS",
    "VALID_HORIZONS",
    "forecast_price",
]
