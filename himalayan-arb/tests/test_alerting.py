"""Tests for the alerting subsystem (U9).

Coverage:

* Rule evaluation — StaleSourceRule, IngestionFailureRule,
  HighConfidenceForecastRule, UnresolvedConflictAgeRule, LLMCostSpikeRule
* Channels — StdoutChannel prints JSON, TelegramChannel no-ops when
  unconfigured, LogFileChannel writes to disk
* Service dedup — an alert with the same deduplication_key is not
  re-sent within the dedup window
"""

from __future__ import annotations

import io
import json
import sys
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from alerting.channels import (
    LogFileChannel,
    SlackWebhookChannel,
    StdoutChannel,
    TelegramChannel,
    build_default_channels,
)
from alerting.rules import (
    HighConfidenceForecastRule,
    IngestionFailureRule,
    LLMCostSpikeRule,
    StaleSourceRule,
    UnresolvedConflictAgeRule,
)
from alerting.schemas import Alert
from alerting.service import run_alert_cycle
from shared.config import Config
from shared.db import get_engine, get_session_factory, init_schema
from shared.models import (
    AlertSent,
    Base,
    Commodity,
    Confidence,
    Conflict,
    ConflictCategory,
    Direction,
    Forecast,
    Grade,
    IngestionRun,
    LLMCall,
    MagnitudeBand,
    SourceRegistry,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def db_session(test_config: Config) -> Session:
    """A fresh SQLite session with the schema created and every table empty."""
    engine = get_engine(test_config)
    Base.metadata.drop_all(engine)  # ensure clean slate across tests
    init_schema(engine)
    factory = get_session_factory(engine)
    session = factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def _make_source(
    session: Session,
    *,
    name: str,
    commodities: list[str],
    last_success_at: datetime | None,
    tier: int = 2,
) -> SourceRegistry:
    src = SourceRegistry(
        name=name,
        domain=f"{name}.example",
        tier=tier,
        commodity_relevance=commodities,
        poll_frequency_hours=6,
        enabled=True,
        last_success_at=last_success_at,
    )
    session.add(src)
    session.flush()
    return src


# ---------------------------------------------------------------------------
# StaleSourceRule
# ---------------------------------------------------------------------------


def test_stale_source_rule_fires_after_25h(db_session: Session, test_config: Config) -> None:
    """Cardamom source with 26h-old success crosses the 24h threshold."""
    old = datetime.now(UTC) - timedelta(hours=26)
    src = _make_source(
        db_session,
        name="indianspices",
        commodities=[Commodity.LARGE_CARDAMOM.value],
        last_success_at=old,
    )
    fresh = datetime.now(UTC) - timedelta(hours=3)
    _make_source(
        db_session,
        name="ecos",
        commodities=[Commodity.LARGE_CARDAMOM.value],
        last_success_at=fresh,
    )
    db_session.commit()

    alerts = StaleSourceRule().evaluate(db_session, test_config)
    names = [a.context["source_name"] for a in alerts]
    assert "indianspices" in names
    assert "ecos" not in names

    alert = next(a for a in alerts if a.context["source_name"] == "indianspices")
    assert alert.severity == "warning"
    assert alert.rule_name == "StaleSourceRule"
    assert alert.deduplication_key == f"stale_source::{src.name}"
    assert alert.context["threshold_hours"] == test_config.stale_source_default_hours
    assert alert.context["age_hours"] >= 25


def test_stale_source_rule_amriso_uses_168h_threshold(
    db_session: Session, test_config: Config
) -> None:
    """A broom-grass source at 100h old should NOT fire (threshold is 168h)."""
    _make_source(
        db_session,
        name="amriso-portal",
        commodities=[Commodity.BROOM_GRASS.value],
        last_success_at=datetime.now(UTC) - timedelta(hours=100),
    )
    db_session.commit()

    alerts = StaleSourceRule().evaluate(db_session, test_config)
    assert alerts == []


# ---------------------------------------------------------------------------
# IngestionFailureRule
# ---------------------------------------------------------------------------


def test_ingestion_failure_rule_fires_after_three_consecutive_failures(
    db_session: Session, test_config: Config
) -> None:
    src = _make_source(
        db_session,
        name="failing-source",
        commodities=[Commodity.LARGE_CARDAMOM.value],
        last_success_at=datetime.now(UTC) - timedelta(hours=1),
    )
    base = datetime.now(UTC)
    for i in range(3):
        db_session.add(
            IngestionRun(
                source_id=src.id,
                started_at=base - timedelta(minutes=30 * (i + 1)),
                finished_at=base - timedelta(minutes=30 * (i + 1) - 5),
                status="failure",
                facts_extracted=0,
                error_message=f"boom-{i}",
                correlation_id=f"corr-{i}",
            )
        )
    db_session.commit()

    alerts = IngestionFailureRule().evaluate(db_session, test_config)
    assert len(alerts) == 1
    assert alerts[0].severity == "error"
    assert alerts[0].context["source_name"] == "failing-source"


def test_ingestion_failure_rule_silent_if_last_success(
    db_session: Session, test_config: Config
) -> None:
    src = _make_source(
        db_session,
        name="intermittent",
        commodities=[Commodity.LARGE_CARDAMOM.value],
        last_success_at=datetime.now(UTC),
    )
    now = datetime.now(UTC)
    db_session.add_all(
        [
            IngestionRun(
                source_id=src.id,
                started_at=now - timedelta(minutes=90),
                finished_at=now - timedelta(minutes=85),
                status="failure",
                facts_extracted=0,
                correlation_id="a",
            ),
            IngestionRun(
                source_id=src.id,
                started_at=now - timedelta(minutes=60),
                finished_at=now - timedelta(minutes=55),
                status="success",
                facts_extracted=3,
                correlation_id="b",
            ),
            IngestionRun(
                source_id=src.id,
                started_at=now - timedelta(minutes=30),
                finished_at=now - timedelta(minutes=25),
                status="failure",
                facts_extracted=0,
                correlation_id="c",
            ),
        ]
    )
    db_session.commit()

    alerts = IngestionFailureRule().evaluate(db_session, test_config)
    assert alerts == []


# ---------------------------------------------------------------------------
# HighConfidenceForecastRule
# ---------------------------------------------------------------------------


def _make_forecast(
    session: Session,
    *,
    commodity: Commodity,
    grade: Grade,
    confidence: Confidence,
    generated_at: datetime | None = None,
) -> Forecast:
    fc = Forecast(
        commodity=commodity,
        grade=grade,
        horizon="1w",
        direction=Direction.UP,
        magnitude_band=MagnitudeBand.MODERATE,
        confidence=confidence,
        reasoning="Signal converged on all three tiers.",
        evidence_fact_ids=[1, 2, 3],
        generated_at=generated_at or datetime.now(UTC),
        staleness_flag=False,
        human_reviewed=False,
        model_version="rules-v0.1",
    )
    session.add(fc)
    session.flush()
    return fc


def test_high_confidence_forecast_rule_fires_when_no_conflict(
    db_session: Session, test_config: Config
) -> None:
    _make_forecast(
        db_session,
        commodity=Commodity.LARGE_CARDAMOM,
        grade=Grade.BADADANA,
        confidence=Confidence.HIGH,
    )
    db_session.commit()

    alerts = HighConfidenceForecastRule().evaluate(db_session, test_config)
    assert len(alerts) == 1
    assert alerts[0].severity == "info"
    assert alerts[0].context["confidence"] == "high"


def test_high_confidence_forecast_rule_suppressed_by_unresolved_conflict(
    db_session: Session, test_config: Config
) -> None:
    _make_forecast(
        db_session,
        commodity=Commodity.LARGE_CARDAMOM,
        grade=Grade.BADADANA,
        confidence=Confidence.HIGH,
    )
    db_session.add(
        Conflict(
            fact_ids=[10, 11],
            commodity=Commodity.LARGE_CARDAMOM,
            grade=Grade.BADADANA,
            timeframe_start=date.today() - timedelta(days=2),
            timeframe_end=date.today(),
            description="Spices Board vs Nepal ministry disagree.",
            reasoning="Two-source divergence outside 10% tolerance.",
            categorized_as=ConflictCategory.SOURCE_TIER_MISMATCH.value,
            resolved=False,
        )
    )
    db_session.commit()

    alerts = HighConfidenceForecastRule().evaluate(db_session, test_config)
    assert alerts == []


def test_high_confidence_alert_dedupes_within_24h(
    db_session: Session, test_config: Config
) -> None:
    """Two consecutive cycles emit the same alert once."""
    _make_forecast(
        db_session,
        commodity=Commodity.LARGE_CARDAMOM,
        grade=Grade.BADADANA,
        confidence=Confidence.HIGH,
    )
    db_session.commit()

    channels = [StdoutChannel(test_config)]
    summary1 = run_alert_cycle(db_session, test_config, channels)
    db_session.commit()
    summary2 = run_alert_cycle(db_session, test_config, channels)
    db_session.commit()

    assert summary1.alerts_sent >= 1
    # Same forecast, same dedup key → suppressed on second cycle.
    assert summary2.alerts_sent == 0
    assert summary2.alerts_deduped >= 1

    stored = db_session.query(AlertSent).all()
    assert len(stored) == summary1.alerts_sent


# ---------------------------------------------------------------------------
# UnresolvedConflictAgeRule
# ---------------------------------------------------------------------------


def test_unresolved_conflict_age_rule(
    db_session: Session, test_config: Config
) -> None:
    old = datetime.now(UTC) - timedelta(days=test_config.unresolved_conflict_age_days + 1)
    young = datetime.now(UTC) - timedelta(days=1)

    old_row = Conflict(
        fact_ids=[1, 2],
        commodity=Commodity.LARGE_CARDAMOM,
        grade=Grade.BADADANA,
        timeframe_start=date.today() - timedelta(days=10),
        timeframe_end=date.today() - timedelta(days=9),
        description="Old unresolved divergence.",
        reasoning="Nothing done for over a week.",
        categorized_as=ConflictCategory.SOURCE_TIER_MISMATCH.value,
        resolved=False,
        created_at=old,
    )
    young_row = Conflict(
        fact_ids=[3, 4],
        commodity=Commodity.GINGER,
        grade=Grade.FRESH,
        timeframe_start=date.today() - timedelta(days=2),
        timeframe_end=date.today() - timedelta(days=1),
        description="Fresh divergence.",
        reasoning="Detected yesterday.",
        categorized_as=ConflictCategory.SOURCE_TIER_MISMATCH.value,
        resolved=False,
        created_at=young,
    )
    db_session.add_all([old_row, young_row])
    db_session.commit()

    alerts = UnresolvedConflictAgeRule().evaluate(db_session, test_config)
    assert len(alerts) == 1
    assert alerts[0].context["conflict_id"] == old_row.id
    assert alerts[0].severity == "warning"


# ---------------------------------------------------------------------------
# LLMCostSpikeRule
# ---------------------------------------------------------------------------


def test_llm_cost_spike_when_threshold_exceeded(
    db_session: Session, test_config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sum of today's llm_calls > ceiling → critical alert."""
    monkeypatch.setattr(test_config, "llm_daily_cost_ceiling_usd", 5.0)

    now = datetime.now(UTC)
    for _ in range(3):
        db_session.add(
            LLMCall(
                called_at=now,
                model="claude-sonnet-4-6",
                prompt_hash="abc" * 21 + "d",  # 64 chars
                prompt_tokens=1000,
                completion_tokens=500,
                cost_usd=Decimal("2.5"),
                latency_ms=100,
                success=True,
                correlation_id="corr",
            )
        )
    db_session.commit()

    alerts = LLMCostSpikeRule().evaluate(db_session, test_config)
    assert len(alerts) == 1
    assert alerts[0].severity == "critical"
    assert alerts[0].context["cost_today_usd"] >= 7.5


def test_llm_cost_spike_below_threshold_silent(
    db_session: Session, test_config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(test_config, "llm_daily_cost_ceiling_usd", 100.0)
    db_session.add(
        LLMCall(
            called_at=datetime.now(UTC),
            model="claude-sonnet-4-6",
            prompt_hash="a" * 64,
            prompt_tokens=1000,
            completion_tokens=500,
            cost_usd=Decimal("0.5"),
            latency_ms=100,
            success=True,
        )
    )
    db_session.commit()

    alerts = LLMCostSpikeRule().evaluate(db_session, test_config)
    assert alerts == []


# ---------------------------------------------------------------------------
# Channels
# ---------------------------------------------------------------------------


def _mk_alert(**overrides) -> Alert:
    defaults = dict(
        severity="info",
        rule_name="TestRule",
        title="Hello",
        body="This is the body.",
        context={"k": "v"},
        deduplication_key="test::1",
    )
    defaults.update(overrides)
    return Alert(**defaults)


def test_stdout_channel_prints_json(
    test_config: Config, capsys: pytest.CaptureFixture[str]
) -> None:
    channel = StdoutChannel(test_config)
    alert = _mk_alert()
    result = channel.send(alert)
    captured = capsys.readouterr().out.strip().splitlines()

    assert result is True
    assert len(captured) == 1
    parsed = json.loads(captured[-1])
    assert parsed["title"] == "Hello"
    assert parsed["severity"] == "info"
    assert parsed["rule_name"] == "TestRule"
    assert parsed["deduplication_key"] == "test::1"


def test_telegram_channel_noop_when_not_configured(test_config: Config) -> None:
    # telegram_bot_token / telegram_chat_id are unset in tests.
    channel = TelegramChannel(test_config)
    result = channel.send(_mk_alert())
    assert result is None


def test_slack_channel_noop_when_not_configured(test_config: Config) -> None:
    channel = SlackWebhookChannel(test_config)
    assert channel.send(_mk_alert()) is None


def test_log_file_channel_appends_json_lines(
    test_config: Config, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_path = tmp_path / "alerts.log"
    monkeypatch.setattr(test_config, "alerts_log_path", str(log_path))

    channel = LogFileChannel(test_config)
    assert channel.send(_mk_alert(title="one")) is True
    assert channel.send(_mk_alert(title="two")) is True

    lines = log_path.read_text().strip().splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["title"] == "one"
    assert json.loads(lines[1])["title"] == "two"


def test_build_default_channels_includes_stdout_and_logfile(
    test_config: Config,
) -> None:
    channels = build_default_channels(test_config)
    names = [c.name for c in channels]
    assert "StdoutChannel" in names
    assert "LogFileChannel" in names
    # Unconfigured channels absent.
    assert "TelegramChannel" not in names
    assert "SlackWebhookChannel" not in names
    assert "EmailChannel" not in names


# ---------------------------------------------------------------------------
# Service — end-to-end cycle behaviour
# ---------------------------------------------------------------------------


def test_run_alert_cycle_empty_state(db_session: Session, test_config: Config) -> None:
    """With no rows anywhere, no alerts are generated and no rows are written."""
    summary = run_alert_cycle(db_session, test_config, channels=[StdoutChannel(test_config)])
    db_session.commit()
    assert summary.alerts_generated == 0
    assert summary.alerts_sent == 0
    assert db_session.query(AlertSent).count() == 0


def test_channel_exception_does_not_break_cycle(
    db_session: Session, test_config: Config
) -> None:
    """A channel that raises must not crash the cycle."""

    class ExplodingChannel:
        name = "ExplodingChannel"

        def send(self, alert: Alert) -> bool:
            raise RuntimeError("boom")

    _make_forecast(
        db_session,
        commodity=Commodity.LARGE_CARDAMOM,
        grade=Grade.BADADANA,
        confidence=Confidence.HIGH,
    )
    db_session.commit()

    channels = [ExplodingChannel(), StdoutChannel(test_config)]
    summary = run_alert_cycle(db_session, test_config, channels)
    db_session.commit()

    assert summary.alerts_sent >= 1
    row = db_session.query(AlertSent).first()
    assert row is not None
    assert "StdoutChannel" in row.channels_delivered
    assert "ExplodingChannel" not in row.channels_delivered


# ---------------------------------------------------------------------------
# Cost tracking
# ---------------------------------------------------------------------------


def test_compute_call_cost_sonnet_pricing() -> None:
    from shared.costs import compute_call_cost

    cost = compute_call_cost(1000, 500, "claude-sonnet-4-6")
    # 1000 * 0.003 / 1000 + 500 * 0.015 / 1000 = 0.003 + 0.0075 = 0.0105
    assert cost == Decimal("0.010500")


def test_compute_call_cost_unknown_model_returns_zero() -> None:
    from shared.costs import compute_call_cost

    assert compute_call_cost(1000, 500, "unicorn-model-9000") == Decimal("0")


def test_compute_call_cost_clamps_negatives() -> None:
    from shared.costs import compute_call_cost

    assert compute_call_cost(-10, -20, "claude-sonnet-4-6") == Decimal("0")
    assert compute_call_cost(None, None, "claude-sonnet-4-6") == Decimal("0")
