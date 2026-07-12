"""Unit tests for the forecast engine (Layer A + Layer C + orchestrator).

All tests use pure synthetic DataFrames with known statistical properties so
the assertions are deterministic and refactor-safe.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from forecast import ForecastResult, forecast_price
from forecast.baseline import (
    HORIZON_LAG_DAYS,
    LAYER_C_VERSION,
    naive_forecast,
    run_layer_c,
    seasonal_naive_forecast,
)
from forecast.engine import MODEL_VERSION, REQUIRED_COLUMNS, _downgrade_confidence
from forecast.rules import (
    CONFIDENCE_LOW_MAX,
    CONFIDENCE_MED_MAX,
    LAYER_A_VERSION,
    MOMENTUM_7D_BAND_PCT,
    rule_magnitude_band,
    rule_momentum_7d,
    rule_momentum_14d,
    rule_sparse_data,
    rule_tier1_freshness,
    rule_tier_weighted_confidence,
    run_layer_a,
)
from forecast.schemas import LayerAOutput, LayerCOutput
from shared.exceptions import ForecastError

# --------------------------------------------------------------------------- #
# Helpers / fixtures                                                           #
# --------------------------------------------------------------------------- #

COMMODITY = "cardamom"
GRADE = "Badadana"
UNIT = "INR/kg"
LOCATION = "Singtam"
NOW = datetime(2026, 7, 4, 12, 0, 0, tzinfo=timezone.utc)


def _mk_facts(
    prices: list[float],
    *,
    end_date: date = NOW.date(),
    commodity: str = COMMODITY,
    grade: str = GRADE,
    tier: int | list[int] = 1,
    confidence: str = "high",
    start_id: int = 1,
    daily: bool = True,
) -> pd.DataFrame:
    """Build a synthetic ``price_facts`` DataFrame.

    ``prices[-1]`` is the price on ``end_date``; earlier entries walk back one
    day per row (``daily=True``).  ``tier`` may be a scalar (applied to every
    row) or a list matching ``prices``.
    """
    n = len(prices)
    tiers = [tier] * n if isinstance(tier, int) else list(tier)
    assert len(tiers) == n, "tier list length must match prices length"
    dates: list[date] = [
        end_date - timedelta(days=(n - 1 - i) if daily else 0) for i in range(n)
    ]
    rows = []
    for i, (p, d, t) in enumerate(zip(prices, dates, tiers)):
        rows.append(
            {
                "id": start_id + i,
                "commodity": commodity,
                "grade": grade,
                "value_numeric": float(p),
                "unit": UNIT,
                "location": LOCATION,
                "event_date": d,
                "fetch_datetime": datetime.combine(d, datetime.min.time(), tzinfo=timezone.utc),
                "source_tier": int(t),
                "confidence": confidence,
            }
        )
    return pd.DataFrame(rows)


@pytest.fixture
def upward_trend_df() -> pd.DataFrame:
    """30 daily facts trending 2000 → 3000 (Tier-1).

    A linear 2000→2500 ramp puts the latest price only ~2% above MA7, which
    (correctly) sits below our 3% momentum threshold.  We use a 2000→3000
    ramp so the recent week is unambiguously above the trailing average and
    the 'up' signal fires cleanly.
    """
    prices = list(np.linspace(2000.0, 3000.0, num=30))
    return _mk_facts(prices)


@pytest.fixture
def downward_trend_df() -> pd.DataFrame:
    """30 daily facts trending 3000 → 2000 (Tier-1).  Mirror of the up ramp."""
    prices = list(np.linspace(3000.0, 2000.0, num=30))
    return _mk_facts(prices)


@pytest.fixture
def flat_df() -> pd.DataFrame:
    """30 daily facts constant at 2200 (Tier-1)."""
    return _mk_facts([2200.0] * 30)


@pytest.fixture
def sparse_df() -> pd.DataFrame:
    """3 facts in the last 21 days — too few for a directional call."""
    end = NOW.date()
    prices = [2000.0, 2100.0, 2200.0]
    rows = []
    for i, (p, offset) in enumerate(zip(prices, [15, 10, 3])):
        d = end - timedelta(days=offset)
        rows.append(
            {
                "id": i + 1,
                "commodity": COMMODITY,
                "grade": GRADE,
                "value_numeric": p,
                "unit": UNIT,
                "location": LOCATION,
                "event_date": d,
                "fetch_datetime": datetime.combine(d, datetime.min.time(), tzinfo=timezone.utc),
                "source_tier": 1,
                "confidence": "high",
            }
        )
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# High-level engine tests                                                      #
# --------------------------------------------------------------------------- #


def test_forecast_up_direction(upward_trend_df: pd.DataFrame) -> None:
    result = forecast_price(upward_trend_df, COMMODITY, GRADE, "1w", now=NOW)
    assert isinstance(result, ForecastResult)
    assert result.direction == "up"
    assert result.commodity == COMMODITY
    assert result.grade == GRADE
    assert result.horizon == "1w"
    assert result.model_version == MODEL_VERSION
    assert result.magnitude_band in {"slight", "moderate", "sharp"}
    assert result.evidence_fact_ids  # non-empty
    assert result.staleness_flag is False


def test_forecast_down_direction(downward_trend_df: pd.DataFrame) -> None:
    result = forecast_price(downward_trend_df, COMMODITY, GRADE, "1w", now=NOW)
    assert result.direction == "down"
    assert result.magnitude_band in {"slight", "moderate", "sharp"}
    assert result.staleness_flag is False


def test_forecast_stable_when_flat(flat_df: pd.DataFrame) -> None:
    result = forecast_price(flat_df, COMMODITY, GRADE, "1w", now=NOW)
    assert result.direction == "stable"
    assert result.magnitude_band is None  # no band for stable per rule
    assert result.staleness_flag is False


def test_insufficient_signal_when_sparse(sparse_df: pd.DataFrame) -> None:
    result = forecast_price(sparse_df, COMMODITY, GRADE, "1w", now=NOW)
    assert result.direction == "insufficient_signal"
    assert result.magnitude_band is None
    assert result.confidence == "low"
    assert "RULE_SPARSE_DATA" in result.layer_a_output["rules_fired"]


def test_staleness_flag() -> None:
    """Latest fact is 10 days old → cardamom is stale (threshold=7d)."""
    end = NOW.date() - timedelta(days=10)
    df = _mk_facts([2000.0 + 10 * i for i in range(20)], end_date=end)
    result = forecast_price(df, COMMODITY, GRADE, "1w", now=NOW)
    assert result.staleness_flag is True
    assert result.layer_a_output["days_since_latest_tier1_fact"] == 10


def test_layer_disagreement_downgrades_confidence() -> None:
    """Layer A says 'up' (recent spike) but seasonal-naive 7d-back was even higher → C says 'down'."""
    # Build 20 daily facts: mostly around 2500 with a mild dip mid-series to
    # give MA7 ~ 2530 and latest 2600 → Layer A says UP.
    # But 7 days ago the price was 2700 → seasonal-naive Layer C says DOWN.
    end = NOW.date()
    base_prices = [
        2500,  # -19d
        2510,
        2520,
        2530,
        2540,
        2500,
        2600,  # -13d
        2610,
        2620,
        2630,
        2640,
        2650,
        2700,  # -7d  (seasonal reference for 1w horizon)
        2510,  # -6d
        2500,  # -5d
        2490,
        2500,
        2510,
        2530,
        2600,  # -0d  latest
    ]
    df = _mk_facts([float(p) for p in base_prices], end_date=end, tier=1)
    result = forecast_price(df, COMMODITY, GRADE, "1w", now=NOW)
    # Sanity: Layer A must be up, Layer C seasonal must be down for the test
    # to actually exercise the downgrade path.
    layer_a = result.layer_a_output
    layer_c = result.layer_c_output
    assert layer_a["direction"] == "up", f"Layer A expected up, got {layer_a['direction']}"
    assert (
        layer_c["seasonal_naive_direction"] == "down"
    ), f"Layer C seasonal expected down, got {layer_c['seasonal_naive_direction']}"
    assert result.layers_agree is False
    # Full-tier1, 20 facts → base confidence is 'high'; downgrade one notch = 'medium'.
    assert result.confidence == "medium"


def test_magnitude_band_thresholds() -> None:
    """Directly exercise the banding rule at 2%, 5%, and 10% deviations."""
    assert rule_magnitude_band("up", 0.02) == "slight"
    assert rule_magnitude_band("up", 0.05) == "moderate"
    assert rule_magnitude_band("up", 0.10) == "sharp"
    # Negative deviations map identically (symmetric).
    assert rule_magnitude_band("down", -0.02) == "slight"
    assert rule_magnitude_band("down", -0.05) == "moderate"
    assert rule_magnitude_band("down", -0.10) == "sharp"
    # Stable and insufficient_signal always return None.
    assert rule_magnitude_band("stable", 0.10) is None
    assert rule_magnitude_band("insufficient_signal", 0.10) is None


def test_confidence_high_with_many_tier1_facts() -> None:
    """15 tier-1 facts → base_score = 1.0 * 1.0 = 1.0 → 'high'."""
    df = _mk_facts([2000.0 + i * 5 for i in range(15)], tier=1)
    result = forecast_price(df, COMMODITY, GRADE, "1w", now=NOW)
    assert result.layer_a_output["tier_confidence"] == "high"


def test_confidence_low_with_few_tier3_facts() -> None:
    """5 tier-3 facts (min for signal) but tier-weighted base_score is:
    (1/3) * min(5/10, 1) = 0.333 * 0.5 = 0.166 → 'low'.

    Note: staleness fires (no tier-1) but that doesn't change
    ``tier_confidence`` itself — we assert on the tier-weighted output.
    """
    df = _mk_facts([2000.0 + i * 5 for i in range(5)], tier=3)
    la = run_layer_a(df, COMMODITY, GRADE, "1w", now=NOW)
    assert la.tier_confidence == "low"


def test_forecast_result_is_frozen(upward_trend_df: pd.DataFrame) -> None:
    result = forecast_price(upward_trend_df, COMMODITY, GRADE, "1w", now=NOW)
    with pytest.raises((ValidationError, TypeError)):
        result.direction = "down"  # type: ignore[misc]


def test_reasoning_cites_rules(upward_trend_df: pd.DataFrame) -> None:
    result = forecast_price(upward_trend_df, COMMODITY, GRADE, "1w", now=NOW)
    for rule_name in result.layer_a_output["rules_fired"]:
        # Every fired rule appears in the reasoning string.
        assert rule_name in result.reasoning, f"missing {rule_name!r} in reasoning"
    assert "Layer A" in result.reasoning
    assert "Layer C" in result.reasoning
    assert "Confidence" in result.reasoning


# --------------------------------------------------------------------------- #
# Rule-level unit tests                                                        #
# --------------------------------------------------------------------------- #


def test_rule_momentum_7d_up_down_stable() -> None:
    band = MOMENTUM_7D_BAND_PCT
    up_signal, up_dev = rule_momentum_7d(latest_price=1050.0, ma7=1000.0)
    assert up_signal == "up"
    assert up_dev == pytest.approx(0.05)
    down_signal, down_dev = rule_momentum_7d(latest_price=950.0, ma7=1000.0)
    assert down_signal == "down"
    assert down_dev == pytest.approx(-0.05)
    stable_signal, _ = rule_momentum_7d(latest_price=1000.0 * (1 + band / 2), ma7=1000.0)
    assert stable_signal == "stable"


def test_rule_momentum_14d_boundary() -> None:
    # 14d band is 5% — exactly on the boundary is stable (strict inequality).
    signal, dev = rule_momentum_14d(latest_price=1050.0, ma14=1000.0)
    assert signal == "stable"
    assert dev == pytest.approx(0.05)
    signal, _ = rule_momentum_14d(latest_price=1055.0, ma14=1000.0)
    assert signal == "up"


def test_rule_momentum_nan_ma_returns_stable() -> None:
    signal, dev = rule_momentum_7d(latest_price=1000.0, ma7=float("nan"))
    assert signal == "stable"
    assert dev != dev  # NaN


def test_rule_tier_weighted_confidence_edges() -> None:
    conf, score = rule_tier_weighted_confidence([])
    assert conf == "low"
    assert score == 0.0
    conf, score = rule_tier_weighted_confidence([1] * 15)
    assert conf == "high"
    assert score == pytest.approx(1.0)
    # Below saturation and lower tier → attenuated.
    conf, score = rule_tier_weighted_confidence([5] * 3)
    assert conf == "low"
    assert score < CONFIDENCE_LOW_MAX


def test_rule_tier_weighted_confidence_zero_tier_is_penalised() -> None:
    # Tier 0 (invalid) is coerced to worst tier 5 rather than raising 1/0.
    conf, score = rule_tier_weighted_confidence([0])
    assert conf == "low"
    assert score == pytest.approx((1 / 5) * (1 / 10))


def test_rule_sparse_data_detects_short_series() -> None:
    df = _mk_facts([2000.0, 2100.0], daily=True)
    is_sparse, count = rule_sparse_data(df, NOW)
    assert is_sparse
    assert count == 2


def test_rule_tier1_freshness_no_tier1_facts() -> None:
    df = _mk_facts([2000.0 + i for i in range(10)], tier=3)
    stale, age = rule_tier1_freshness(df, COMMODITY, NOW)
    assert stale is True
    assert age is None


def test_rule_tier1_freshness_fresh_tier1() -> None:
    df = _mk_facts([2000.0 + i for i in range(10)], tier=1)
    stale, age = rule_tier1_freshness(df, COMMODITY, NOW)
    assert stale is False
    assert age is not None and age <= 7


# --------------------------------------------------------------------------- #
# Layer C unit tests                                                           #
# --------------------------------------------------------------------------- #


def test_naive_forecast_empty_df() -> None:
    empty = _mk_facts([]).drop(index=[]) if False else pd.DataFrame(
        columns=list(REQUIRED_COLUMNS)
    )
    assert naive_forecast(empty) == "stable"


def test_naive_forecast_single_row() -> None:
    df = _mk_facts([1000.0])
    assert naive_forecast(df) == "stable"


def test_naive_forecast_direction_from_last_two() -> None:
    assert naive_forecast(_mk_facts([1000.0, 1050.0])) == "up"
    assert naive_forecast(_mk_facts([1050.0, 1000.0])) == "down"
    # Within the 1% deadband → stable.
    assert naive_forecast(_mk_facts([1000.0, 1005.0])) == "stable"


def test_seasonal_naive_forecast_returns_reference() -> None:
    prices = [1000.0 + i * 10 for i in range(15)]
    df = _mk_facts(prices)
    direction, ref = seasonal_naive_forecast(df, horizon_days=7)
    assert ref is not None
    assert direction == "up"  # latest is 1140, 7d-back was ~1070.


def test_seasonal_naive_forecast_single_row_returns_stable() -> None:
    df = _mk_facts([1000.0])
    direction, ref = seasonal_naive_forecast(df, horizon_days=7)
    assert direction == "stable"
    assert ref is None


def test_run_layer_c_populates_all_fields() -> None:
    df = _mk_facts([1000.0 + i * 10 for i in range(20)])
    lc = run_layer_c(df, COMMODITY, GRADE, "1w")
    assert isinstance(lc, LayerCOutput)
    assert lc.seasonal_lag_days == HORIZON_LAG_DAYS["1w"]
    assert lc.latest_price == pytest.approx(1000.0 + 19 * 10)
    assert lc.ma7 > 0
    assert lc.ma14 > 0


def test_layer_c_version_constant() -> None:
    assert LAYER_C_VERSION == "rules-v0.1"


# --------------------------------------------------------------------------- #
# Layer A aggregate tests                                                      #
# --------------------------------------------------------------------------- #


def test_run_layer_a_returns_layeraoutput(upward_trend_df: pd.DataFrame) -> None:
    la = run_layer_a(upward_trend_df, COMMODITY, GRADE, "1w", now=NOW)
    assert isinstance(la, LayerAOutput)
    assert la.direction == "up"
    assert la.fact_count_trailing_21d > 0
    assert la.latest_price > la.ma7  # trending up


def test_run_layer_a_short_circuits_on_sparse(sparse_df: pd.DataFrame) -> None:
    la = run_layer_a(sparse_df, COMMODITY, GRADE, "1w", now=NOW)
    assert la.direction == "insufficient_signal"
    assert la.rules_fired == ["RULE_SPARSE_DATA"]


def test_layer_a_version_constant() -> None:
    assert LAYER_A_VERSION == "rules-v0.1"


# --------------------------------------------------------------------------- #
# Input-validation tests                                                       #
# --------------------------------------------------------------------------- #


def test_invalid_horizon_raises(upward_trend_df: pd.DataFrame) -> None:
    with pytest.raises(ForecastError) as exc:
        forecast_price(upward_trend_df, COMMODITY, GRADE, "3w", now=NOW)
    assert "horizon" in str(exc.value).lower()


def test_missing_columns_raises() -> None:
    bad_df = pd.DataFrame({"id": [1], "commodity": ["cardamom"]})
    with pytest.raises(ForecastError) as exc:
        forecast_price(bad_df, COMMODITY, GRADE, "1w", now=NOW)
    assert "missing" in str(exc.value).lower()


def test_non_dataframe_raises() -> None:
    with pytest.raises(ForecastError):
        forecast_price([1, 2, 3], COMMODITY, GRADE, "1w", now=NOW)  # type: ignore[arg-type]


def test_empty_commodity_raises(upward_trend_df: pd.DataFrame) -> None:
    with pytest.raises(ForecastError):
        forecast_price(upward_trend_df, "", GRADE, "1w", now=NOW)


def test_empty_grade_raises(upward_trend_df: pd.DataFrame) -> None:
    with pytest.raises(ForecastError):
        forecast_price(upward_trend_df, COMMODITY, "", "1w", now=NOW)


def test_no_matching_rows_raises(upward_trend_df: pd.DataFrame) -> None:
    with pytest.raises(ForecastError) as exc:
        forecast_price(upward_trend_df, "ginger", GRADE, "1w", now=NOW)
    assert "no facts" in str(exc.value).lower()


# --------------------------------------------------------------------------- #
# Miscellaneous                                                                #
# --------------------------------------------------------------------------- #


def test_downgrade_confidence_ladder() -> None:
    assert _downgrade_confidence("high") == "medium"
    assert _downgrade_confidence("medium") == "low"
    assert _downgrade_confidence("low") == "low"  # floor


def test_horizon_2w_uses_14_day_lag(upward_trend_df: pd.DataFrame) -> None:
    result = forecast_price(upward_trend_df, COMMODITY, GRADE, "2w", now=NOW)
    assert result.horizon == "2w"
    assert result.layer_c_output["seasonal_lag_days"] == 14


def test_result_dict_shapes_are_serialisable(upward_trend_df: pd.DataFrame) -> None:
    result = forecast_price(upward_trend_df, COMMODITY, GRADE, "1w", now=NOW)
    # ``layer_a_output`` / ``layer_c_output`` must be plain dicts (not models)
    # so downstream JSON writers can round-trip them.
    assert isinstance(result.layer_a_output, dict)
    assert isinstance(result.layer_c_output, dict)
    # Basic Pydantic serialisation sanity check.
    dumped = result.model_dump()
    assert dumped["direction"] == result.direction
    assert dumped["model_version"] == MODEL_VERSION


def test_evidence_fact_ids_are_ints(upward_trend_df: pd.DataFrame) -> None:
    result = forecast_price(upward_trend_df, COMMODITY, GRADE, "1w", now=NOW)
    assert all(isinstance(i, int) for i in result.evidence_fact_ids)
    assert len(result.evidence_fact_ids) == len(upward_trend_df)
