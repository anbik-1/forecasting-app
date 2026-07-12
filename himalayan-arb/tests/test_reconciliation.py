"""Unit tests for the reconciliation agent (U5 §3)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from reconciliation.agent import ReconciliationAgent
from reconciliation.schemas import ReconciliationRunSummary
from shared.models import (
    ClaimType,
    Commodity,
    Confidence,
    Conflict,
    ConflictCategory,
    Grade,
    PriceFact,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_fact(
    session: Session,
    *,
    commodity: Commodity = Commodity.LARGE_CARDAMOM,
    grade: Grade = Grade.BOLD,
    value: float | Decimal = Decimal("2000"),
    location: str = "siliguri",
    event_date: date | None = None,
    source_tier: int = 2,
    unit: str = "NPR/kg",
    extraction_note: str | None = None,
    fetch_datetime: datetime | None = None,
    confidence: Confidence = Confidence.MEDIUM,
    claim_type: ClaimType = ClaimType.PRICE,
) -> PriceFact:
    """Build + insert a valid ``PriceFact``.  Returns the flushed row."""
    ev_date = event_date if event_date is not None else date(2026, 7, 3)
    fetch_dt = (
        fetch_datetime
        if fetch_datetime is not None
        else datetime(2026, 7, 3, 12, 0, tzinfo=timezone.utc)
    )
    fact = PriceFact(
        commodity=commodity,
        grade=grade,
        claim_type=claim_type,
        value_numeric=Decimal(str(value)),
        unit=unit,
        location=location,
        event_date=ev_date,
        fetch_datetime=fetch_dt,
        source_url="https://example.test/",
        source_tier=source_tier,
        confidence=confidence,
        extraction_note=extraction_note,
    )
    session.add(fact)
    session.flush()
    return fact


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_detects_material_price_gap(tmp_db_session: Session) -> None:
    """Two cardamom Bold facts 2000 vs 2500 same week same market → conflict."""
    session = tmp_db_session
    _make_fact(session, value=2000, event_date=date(2026, 7, 3), location="siliguri")
    _make_fact(session, value=2500, event_date=date(2026, 7, 4), location="siliguri")

    summary = ReconciliationAgent().run(
        session, lookback_days=7, as_of=date(2026, 7, 5)
    )
    session.commit()

    assert isinstance(summary, ReconciliationRunSummary)
    assert summary.conflicts_found == 1
    assert summary.conflicts_new == 1

    conflicts = session.execute(select(Conflict)).scalars().all()
    assert len(conflicts) == 1
    c = conflicts[0]
    assert c.commodity is Commodity.LARGE_CARDAMOM
    assert c.grade is Grade.BOLD
    assert len(c.fact_ids) == 2
    assert c.resolved is False


def test_categorizes_source_tier_mismatch(tmp_db_session: Session) -> None:
    """tier-1 fact 2000, tier-5 fact 2500 → source_tier_mismatch."""
    session = tmp_db_session
    _make_fact(
        session,
        value=2000,
        event_date=date(2026, 7, 3),
        location="siliguri",
        source_tier=1,
    )
    _make_fact(
        session,
        value=2500,
        event_date=date(2026, 7, 4),
        location="siliguri",
        source_tier=5,
    )

    ReconciliationAgent().run(session, lookback_days=7, as_of=date(2026, 7, 5))
    session.commit()

    c = session.execute(select(Conflict)).scalar_one()
    assert c.categorized_as == ConflictCategory.SOURCE_TIER_MISMATCH.value
    assert "tier" in c.reasoning.lower()


def test_categorizes_different_markets(tmp_db_session: Session) -> None:
    """siliguri 2000 vs gangtok 2500 → different_market_location."""
    session = tmp_db_session
    _make_fact(
        session,
        value=2000,
        event_date=date(2026, 7, 3),
        location="siliguri",
        source_tier=2,
    )
    _make_fact(
        session,
        value=2500,
        event_date=date(2026, 7, 4),
        location="gangtok",
        source_tier=2,
    )

    ReconciliationAgent().run(session, lookback_days=7, as_of=date(2026, 7, 5))
    session.commit()

    c = session.execute(select(Conflict)).scalar_one()
    assert c.categorized_as == ConflictCategory.DIFFERENT_MARKET_LOCATION.value


def test_no_conflict_when_within_threshold(tmp_db_session: Session) -> None:
    """2000 vs 2050 (2.5% gap) for cardamom → no conflict (threshold 10%)."""
    session = tmp_db_session
    _make_fact(session, value=2000, event_date=date(2026, 7, 3))
    _make_fact(session, value=2050, event_date=date(2026, 7, 4))

    summary = ReconciliationAgent().run(
        session, lookback_days=7, as_of=date(2026, 7, 5)
    )
    session.commit()

    assert summary.conflicts_found == 0
    assert summary.conflicts_new == 0
    assert session.execute(select(Conflict)).all() == []


def test_idempotent_rerun(tmp_db_session: Session) -> None:
    """Second run adds 0 new conflicts."""
    session = tmp_db_session
    _make_fact(session, value=2000, event_date=date(2026, 7, 3), location="siliguri")
    _make_fact(session, value=2500, event_date=date(2026, 7, 4), location="siliguri")

    agent = ReconciliationAgent()
    first = agent.run(session, lookback_days=7, as_of=date(2026, 7, 5))
    session.commit()
    second = agent.run(session, lookback_days=7, as_of=date(2026, 7, 5))
    session.commit()

    assert first.conflicts_new == 1
    assert second.conflicts_new == 0
    assert second.conflicts_found == 1  # detected but not inserted
    assert session.execute(select(Conflict)).scalars().all().__len__() == 1


def test_ginger_uses_15_percent_threshold(tmp_db_session: Session) -> None:
    """Ginger 2000 vs 2250 (12.5%) → no conflict (below 15%)."""
    session = tmp_db_session
    _make_fact(
        session,
        commodity=Commodity.GINGER,
        grade=Grade.FRESH,
        value=200,
        event_date=date(2026, 7, 3),
        location="kakarvitta",
    )
    _make_fact(
        session,
        commodity=Commodity.GINGER,
        grade=Grade.FRESH,
        value=225,  # 12.5% gap
        event_date=date(2026, 7, 4),
        location="kakarvitta",
    )
    summary = ReconciliationAgent().run(
        session, lookback_days=7, as_of=date(2026, 7, 5)
    )
    session.commit()
    assert summary.conflicts_new == 0

    # Now bump the max above the 15% threshold and confirm it triggers.
    _make_fact(
        session,
        commodity=Commodity.GINGER,
        grade=Grade.FRESH,
        value=240,  # 240/200 = 1.20 > 1.15
        event_date=date(2026, 7, 5),
        location="kakarvitta",
    )
    summary2 = ReconciliationAgent().run(
        session, lookback_days=7, as_of=date(2026, 7, 5)
    )
    session.commit()
    assert summary2.conflicts_new == 1
    c = session.execute(select(Conflict)).scalar_one()
    assert c.commodity is Commodity.GINGER
    assert c.grade is Grade.FRESH


def test_amriso_uses_20_percent_threshold(tmp_db_session: Session) -> None:
    """Amriso (broom_grass) 100 vs 118 (18%) → no conflict; 100 vs 125 → conflict."""
    session = tmp_db_session
    _make_fact(
        session,
        commodity=Commodity.BROOM_GRASS,
        grade=Grade.UNSPECIFIED,
        value=100,
        event_date=date(2026, 7, 3),
        location="ilam",
    )
    _make_fact(
        session,
        commodity=Commodity.BROOM_GRASS,
        grade=Grade.UNSPECIFIED,
        value=118,  # 18% gap — below 20%
        event_date=date(2026, 7, 4),
        location="ilam",
    )
    summary = ReconciliationAgent().run(
        session, lookback_days=7, as_of=date(2026, 7, 5)
    )
    session.commit()
    assert summary.conflicts_new == 0

    _make_fact(
        session,
        commodity=Commodity.BROOM_GRASS,
        grade=Grade.UNSPECIFIED,
        value=125,  # 125/100 = 1.25 > 1.20
        event_date=date(2026, 7, 5),
        location="ilam",
    )
    summary2 = ReconciliationAgent().run(
        session, lookback_days=7, as_of=date(2026, 7, 5)
    )
    session.commit()
    assert summary2.conflicts_new == 1
    c = session.execute(select(Conflict)).scalar_one()
    assert c.commodity is Commodity.BROOM_GRASS


# ---------------------------------------------------------------------------
# Extra coverage: never modifies underlying facts + tz-aware datetimes
# ---------------------------------------------------------------------------


def test_never_modifies_price_facts(tmp_db_session: Session) -> None:
    """The agent must be read-only against price_facts."""
    session = tmp_db_session
    f1 = _make_fact(session, value=2000, event_date=date(2026, 7, 3))
    f2 = _make_fact(session, value=2500, event_date=date(2026, 7, 4))
    session.commit()
    snapshot = {
        f.id: (
            f.value_numeric,
            f.location,
            f.event_date,
            f.source_tier,
            f.updated_at,
        )
        for f in (f1, f2)
    }

    ReconciliationAgent().run(session, lookback_days=7, as_of=date(2026, 7, 5))
    session.commit()

    for row in session.execute(select(PriceFact)).scalars():
        original = snapshot[row.id]
        assert row.value_numeric == original[0]
        assert row.location == original[1]
        assert row.event_date == original[2]
        assert row.source_tier == original[3]
        # updated_at MAY get a bump if SQLAlchemy touches the row; the
        # important invariant is that the row's data is unchanged.


def test_summary_timestamps_are_timezone_aware(tmp_db_session: Session) -> None:
    """No naive datetimes anywhere in the summary."""
    session = tmp_db_session
    _make_fact(session, value=2000)
    _make_fact(session, value=2500, location="gangtok")
    summary: Any = ReconciliationAgent().run(
        session, lookback_days=7, as_of=date(2026, 7, 5)
    )
    session.commit()
    assert summary.started_at.tzinfo is not None
    assert summary.finished_at.tzinfo is not None
    assert summary.finished_at >= summary.started_at
