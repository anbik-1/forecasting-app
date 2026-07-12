"""Unit tests for the U6 Layer B LLM Reasoning agent.

Every test uses :class:`MockAnthropicClient` — no ``ANTHROPIC_API_KEY``
required.  Canned :class:`LayerBOutput` responses are registered under
``hash_prompt(system, user)``.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from forecast import LayerBReasoner, forecast_price
from forecast.layer_b import _summarize_calendar, _summarize_facts, _summarize_layer_a
from forecast.prompts import (
    LAYER_B_PROMPT_VERSION,
    LAYER_B_SYSTEM_PROMPT,
    build_layer_b_user_prompt,
)
from forecast.schemas import LayerBOutput
from shared.llm_client import MockAnthropicClient, hash_prompt

# --------------------------------------------------------------------------- #
# Fixtures                                                                     #
# --------------------------------------------------------------------------- #

COMMODITY = "cardamom"
GRADE = "Badadana"
NOW = datetime(2026, 7, 4, 12, 0, 0, tzinfo=timezone.utc)


def _mk_upward_facts() -> pd.DataFrame:
    """30 daily facts trending 2000 → 3000 (Tier-1)."""
    prices = list(np.linspace(2000.0, 3000.0, num=30))
    end_date = NOW.date()
    rows = []
    for i, p in enumerate(prices):
        d = end_date - timedelta(days=len(prices) - 1 - i)
        rows.append(
            {
                "id": i + 1,
                "commodity": COMMODITY,
                "grade": GRADE,
                "value_numeric": float(p),
                "unit": "INR/kg",
                "location": "Singtam",
                "event_date": d,
                "fetch_datetime": datetime.combine(
                    d, datetime.min.time(), tzinfo=timezone.utc
                ),
                "source_tier": 1,
                "confidence": "high",
            }
        )
    return pd.DataFrame(rows)


def _register_layer_b_response(
    client: MockAnthropicClient,
    *,
    facts_df: pd.DataFrame,
    commodity: str,
    grade: str,
    horizon: str,
    layer_a_summary: str,
    calendar_summary: str,
    response: LayerBOutput,
) -> str:
    """Register a canned LayerBOutput.

    Returns the prompt hash.
    """
    from forecast.layer_b import _summarize_facts

    facts_summary = _summarize_facts(facts_df, commodity, grade)
    user = build_layer_b_user_prompt(
        commodity=commodity,
        grade=grade,
        horizon=horizon,
        facts_summary=facts_summary,
        layer_a_summary=layer_a_summary,
        event_calendar_summary=calendar_summary,
    )
    return client.register_response(
        system=LAYER_B_SYSTEM_PROMPT,
        user=user,
        response=response,
    )


# --------------------------------------------------------------------------- #
# Pure summarizer tests                                                        #
# --------------------------------------------------------------------------- #


def test_summarize_facts_reports_latest_and_ma() -> None:
    df = _mk_upward_facts()
    summary = _summarize_facts(df, COMMODITY, GRADE)
    assert "n_facts=30" in summary
    assert "latest=" in summary
    assert "MA7=" in summary
    assert "MA14=" in summary


def test_summarize_facts_empty_slice() -> None:
    df = _mk_upward_facts()
    summary = _summarize_facts(df, "ginger", GRADE)
    assert "No facts" in summary


def test_summarize_layer_a_includes_rules_fired() -> None:
    layer_a = {
        "direction": "up",
        "tier_confidence": "medium",
        "magnitude_band": "moderate",
        "rules_fired": ["RULE_MOMENTUM_7D:up"],
    }
    out = _summarize_layer_a(layer_a)
    assert "direction=up" in out
    assert "medium" in out
    assert "RULE_MOMENTUM_7D:up" in out


def test_summarize_calendar_none() -> None:
    assert "none active" in _summarize_calendar(None)
    assert "none active" in _summarize_calendar([])


def test_summarize_calendar_lists_entries() -> None:
    entries = [
        {
            "name": "Ramadan 2026",
            "event_type": "festival_demand",
            "active_start": "2026-02-17",
            "active_end": "2026-03-18",
            "commodity_scope": ["large_cardamom"],
        }
    ]
    out = _summarize_calendar(entries)
    assert "Ramadan 2026" in out
    assert "festival_demand" in out


# --------------------------------------------------------------------------- #
# Reasoner-only tests                                                          #
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_layer_b_reasoner_returns_canned_response() -> None:
    df = _mk_upward_facts()
    layer_a_out = {
        "direction": "up",
        "tier_confidence": "medium",
        "magnitude_band": "moderate",
        "rules_fired": ["RULE_MOMENTUM_7D:up"],
    }
    calendar = [
        {
            "name": "Ramadan 2026",
            "event_type": "festival_demand",
            "active_start": "2026-02-17",
            "active_end": "2026-03-18",
            "commodity_scope": ["large_cardamom"],
        }
    ]
    client = MockAnthropicClient()
    _register_layer_b_response(
        client,
        facts_df=df,
        commodity=COMMODITY,
        grade=GRADE,
        horizon="1w",
        layer_a_summary=_summarize_layer_a(layer_a_out),
        calendar_summary=_summarize_calendar(calendar),
        response=LayerBOutput(
            direction="up",
            magnitude_band="moderate",
            confidence="high",
            reasoning="Rising Bold-grade prices align with R-CAR-RAMADAN.",
            rules_referenced=["R-CAR-RAMADAN"],
            event_calendar_influence="Ramadan 2026 window covered by 1w horizon.",
        ),
    )
    reasoner = LayerBReasoner(llm_client=client)
    out = await reasoner.reason(
        facts_df=df,
        commodity=COMMODITY,
        grade=GRADE,
        horizon="1w",
        layer_a_output=layer_a_out,
        event_calendar_entries=calendar,
    )
    assert out.direction == "up"
    assert out.confidence == "high"
    assert out.magnitude_band == "moderate"
    assert "R-CAR-RAMADAN" in out.rules_referenced
    assert "Ramadan" in out.event_calendar_influence
    # model_version always stamped by the reasoner regardless of LLM output.
    assert out.model_version == LAYER_B_PROMPT_VERSION


@pytest.mark.asyncio
async def test_layer_b_mock_client_deterministic() -> None:
    """Same input → same call log hash → same output on a fresh client."""
    df = _mk_upward_facts()
    layer_a_out = {"direction": "up", "tier_confidence": "medium"}

    async def _run_once() -> LayerBOutput:
        client = MockAnthropicClient()
        _register_layer_b_response(
            client,
            facts_df=df,
            commodity=COMMODITY,
            grade=GRADE,
            horizon="1w",
            layer_a_summary=_summarize_layer_a(layer_a_out),
            calendar_summary=_summarize_calendar([]),
            response=LayerBOutput(
                direction="up",
                magnitude_band="slight",
                confidence="medium",
                reasoning="deterministic",
                rules_referenced=["R-FLAT-DEFAULT"],
            ),
        )
        return await LayerBReasoner(llm_client=client).reason(
            facts_df=df,
            commodity=COMMODITY,
            grade=GRADE,
            horizon="1w",
            layer_a_output=layer_a_out,
            event_calendar_entries=[],
        )

    first = await _run_once()
    second = await _run_once()
    assert first == second


@pytest.mark.asyncio
async def test_layer_b_uses_event_calendar_context() -> None:
    """The calendar entries reach the LLM via the user prompt (verified by hash)."""
    df = _mk_upward_facts()
    layer_a_out = {"direction": "up", "tier_confidence": "low"}
    calendar = [
        {
            "name": "Quarantine at Kakarbhitta",
            "event_type": "border_action",
            "active_start": "2026-06-30",
            "active_end": "2026-07-14",
            "commodity_scope": ["ginger"],
        }
    ]

    client = MockAnthropicClient()
    expected_hash = _register_layer_b_response(
        client,
        facts_df=df,
        commodity=COMMODITY,
        grade=GRADE,
        horizon="2w",
        layer_a_summary=_summarize_layer_a(layer_a_out),
        calendar_summary=_summarize_calendar(calendar),
        response=LayerBOutput(
            direction="up",
            magnitude_band="moderate",
            confidence="medium",
            reasoning="Border action noted but not directly on cardamom.",
            rules_referenced=[],
            event_calendar_influence="Kakarbhitta quarantine (ginger scope) noted.",
        ),
    )

    await LayerBReasoner(llm_client=client).reason(
        facts_df=df,
        commodity=COMMODITY,
        grade=GRADE,
        horizon="2w",
        layer_a_output=layer_a_out,
        event_calendar_entries=calendar,
    )
    # The LLM call must have hit exactly the registered prompt-hash.
    hashes = {c["prompt_hash"] for c in client.call_log}
    assert expected_hash in hashes


# --------------------------------------------------------------------------- #
# Engine-integration tests                                                     #
# --------------------------------------------------------------------------- #


def _canned_layer_b_client(response: LayerBOutput) -> MockAnthropicClient:
    """A mock that returns ``response`` for ANY Layer B call (fallback path)."""
    client = MockAnthropicClient()
    # We register nothing under specific hashes; the mock's default fallback
    # returns a schema default.  So we monkey-patch the mock to always return
    # our response by injecting into an internal dict for every call.
    # Simplest: subclass on the fly.
    original = client.complete_structured

    async def _forced(system, user, output_schema, *, purpose=None):
        # Only stub Layer B calls; anything else falls through to the mock
        # default (which is what we want for tests that mix agents).
        if output_schema is LayerBOutput:
            client.call_log.append(
                {
                    "system": system[:50],
                    "user": user[:50],
                    "prompt_hash": hash_prompt(system, user),
                    "purpose": purpose,
                    "success": True,
                    "error_message": None,
                    "model": client.model_name,
                    "latency_ms": 0,
                }
            )
            return response
        return await original(system, user, output_schema, purpose=purpose)

    client.complete_structured = _forced  # type: ignore[method-assign]
    return client


def test_layer_b_off_by_default_preserves_output(monkeypatch) -> None:
    """Baseline: without ``layer_b_enabled`` the ForecastResult matches MVP-Zero."""
    df = _mk_upward_facts()
    result = forecast_price(df, COMMODITY, GRADE, "1w", now=NOW)
    assert result.layer_b_output is None
    assert result.model_version == "rules-v0.1"


def test_layer_b_agrees_with_layer_a_bumps_confidence() -> None:
    """Layer B says 'up' (same as Layer A) → final confidence bumped one notch."""
    df = _mk_upward_facts()
    baseline = forecast_price(df, COMMODITY, GRADE, "1w", now=NOW)
    baseline_conf = baseline.confidence

    client = _canned_layer_b_client(
        LayerBOutput(
            direction="up",
            magnitude_band="moderate",
            confidence="high",
            reasoning="agree",
            rules_referenced=["R-CAR-RAMADAN"],
        )
    )
    with_b = forecast_price(
        df,
        COMMODITY,
        GRADE,
        "1w",
        now=NOW,
        layer_b_enabled=True,
        llm_client=client,
    )
    assert with_b.layer_b_output is not None
    assert with_b.layer_b_output["direction"] == "up"
    # Layer A direction wins; confidence should be at least the baseline
    # and strictly higher if the baseline wasn't already 'high'.
    ladder = ["low", "medium", "high"]
    assert ladder.index(with_b.confidence) >= ladder.index(baseline_conf)
    if baseline_conf != "high":
        assert ladder.index(with_b.confidence) == ladder.index(baseline_conf) + 1
    assert with_b.direction == baseline.direction  # rules dominate


def test_layer_b_disagrees_with_layer_a_downgrades_confidence() -> None:
    """Layer B says 'down' (opposite Layer A 'up') → confidence downgraded."""
    df = _mk_upward_facts()
    baseline = forecast_price(df, COMMODITY, GRADE, "1w", now=NOW)
    baseline_conf = baseline.confidence

    client = _canned_layer_b_client(
        LayerBOutput(
            direction="down",
            magnitude_band="moderate",
            confidence="high",
            reasoning="disagree",
            rules_referenced=["R-CAR-HARVEST"],
        )
    )
    with_b = forecast_price(
        df,
        COMMODITY,
        GRADE,
        "1w",
        now=NOW,
        layer_b_enabled=True,
        llm_client=client,
    )
    assert with_b.direction == baseline.direction  # rules still win
    ladder = ["low", "medium", "high"]
    assert ladder.index(with_b.confidence) <= ladder.index(baseline_conf)
    if baseline_conf != "low":
        assert ladder.index(with_b.confidence) == ladder.index(baseline_conf) - 1
    assert with_b.layer_b_output is not None
    assert "disagree" in with_b.reasoning.lower()


def test_layer_b_enabled_without_client_raises() -> None:
    from shared.exceptions import ForecastError

    df = _mk_upward_facts()
    with pytest.raises(ForecastError):
        forecast_price(
            df, COMMODITY, GRADE, "1w", now=NOW, layer_b_enabled=True
        )


def test_layer_b_output_serialisable() -> None:
    """The layer_b_output dict inside ForecastResult must be JSON-friendly."""
    df = _mk_upward_facts()
    client = _canned_layer_b_client(
        LayerBOutput(
            direction="up",
            magnitude_band="slight",
            confidence="medium",
            reasoning="serialisation test",
            rules_referenced=["R-FLAT-DEFAULT"],
        )
    )
    result = forecast_price(
        df,
        COMMODITY,
        GRADE,
        "1w",
        now=NOW,
        layer_b_enabled=True,
        llm_client=client,
    )
    dumped = result.model_dump()
    assert dumped["layer_b_output"]["direction"] == "up"
    assert dumped["layer_b_output"]["rules_referenced"] == ["R-FLAT-DEFAULT"]
    # Model version must reflect that Layer B was included.
    assert dumped["model_version"] == "rules+layer_b-v0.1"


def test_reasoning_string_cites_layer_b() -> None:
    df = _mk_upward_facts()
    client = _canned_layer_b_client(
        LayerBOutput(
            direction="up",
            magnitude_band="moderate",
            confidence="high",
            reasoning="Layer B narrative sentence",
            rules_referenced=["R-CAR-RAMADAN"],
            event_calendar_influence="Ramadan window is 12d out.",
        )
    )
    result = forecast_price(
        df,
        COMMODITY,
        GRADE,
        "1w",
        now=NOW,
        layer_b_enabled=True,
        llm_client=client,
    )
    assert "Layer B" in result.reasoning
    assert "R-CAR-RAMADAN" in result.reasoning
    assert "Ramadan" in result.reasoning
