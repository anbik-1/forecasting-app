"""Unit tests for :mod:`backtest.report`."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from backtest.report import generate_report
from backtest.schemas import BacktestResult, BacktestRunSummary


def _sample_summary() -> BacktestRunSummary:
    results = [
        BacktestResult(
            event_id="E1",
            predicted_direction="down",
            predicted_magnitude="sharp",
            actual_direction="down",
            actual_magnitude="sharp",
            hit=True,
            magnitude_match="exact",
            confidence_predicted="high",
            staleness_predicted=False,
            latency_days_to_signal=3.0,
            reasoning="test",
        ),
        BacktestResult(
            event_id="E2",
            predicted_direction="up",
            predicted_magnitude="moderate",
            actual_direction="stable",
            actual_magnitude=None,
            hit=False,
            magnitude_match="miss",
            confidence_predicted="medium",
            staleness_predicted=True,
            latency_days_to_signal=3.0,
            reasoning="test",
        ),
        BacktestResult(
            event_id="E3",
            predicted_direction="insufficient_signal",
            predicted_magnitude=None,
            actual_direction="up",
            actual_magnitude="moderate",
            hit=False,
            magnitude_match="miss",
            confidence_predicted="low",
            staleness_predicted=False,
            latency_days_to_signal=None,
            reasoning="test",
        ),
    ]
    return BacktestRunSummary(
        scenario_id="unit_test_v1",
        run_at=datetime(2026, 7, 4, 12, 0, tzinfo=UTC),
        total_events=3,
        hits=1,
        hit_rate=1 / 3,
        false_positives=1,
        avg_latency_days=3.0,
        results=results,
        model_version="rules-v0.1",
        layer_b_enabled=False,
        magnitude_exact=1,
        magnitude_partial=0,
        per_commodity_hit_rate={"ginger": 1.0, "large_cardamom": 0.0},
        per_horizon_hit_rate={"2w": 1 / 3},
        correlation_id="cid-1234",
    )


def test_markdown_report_includes_all_events() -> None:
    summary = _sample_summary()
    md = generate_report(summary, output_format="markdown")
    for event in summary.results:
        assert f"| {event.event_id} |" in md


def test_report_shows_hit_rate_percentage() -> None:
    summary = _sample_summary()
    md = generate_report(summary, output_format="markdown")
    # hit_rate ~= 33.3%
    assert "33.3%" in md
    assert "Hit rate" in md


def test_report_includes_scenario_and_model_version() -> None:
    summary = _sample_summary()
    md = generate_report(summary, output_format="markdown")
    assert "unit_test_v1" in md
    assert "rules-v0.1" in md


def test_report_json_is_valid() -> None:
    summary = _sample_summary()
    js = generate_report(summary, output_format="json")
    data = json.loads(js)
    assert data["scenario_id"] == "unit_test_v1"
    assert data["total_events"] == 3
    assert len(data["results"]) == 3


def test_report_shows_per_commodity_and_per_horizon() -> None:
    summary = _sample_summary()
    md = generate_report(summary, output_format="markdown")
    assert "Per-commodity hit-rate" in md
    assert "Per-horizon hit-rate" in md
    assert "ginger" in md
    assert "large_cardamom" in md
