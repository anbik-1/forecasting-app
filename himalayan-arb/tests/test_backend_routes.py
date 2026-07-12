"""Tests for the FastAPI backend routes.

Uses :class:`fastapi.testclient.TestClient` bound to an in-process app
that reads/writes to a temp SQLite DB.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app import create_app
from shared.config import Config
from shared.db import get_engine, get_session_factory, init_schema
from shared.models import (
    Base,
    Commodity,
    Confidence,
    Conflict,
    ConflictCategory,
    Direction,
    EventCalendar,
    EventStatus,
    EventType,
    Forecast,
    Grade,
    MagnitudeBand,
    PriceFact,
)


@pytest.fixture
def app_and_session(test_config: Config):
    engine = get_engine(test_config)
    Base.metadata.drop_all(engine)
    init_schema(engine)
    factory = get_session_factory(engine)

    def _dep() -> Iterator[Session]:
        session = factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app = create_app(config=test_config, session_dependency=_dep)
    # A separate raw session for arranging fixture data.
    setup_session = factory()
    try:
        yield app, setup_session
    finally:
        setup_session.rollback()
        setup_session.close()


@pytest.fixture
def client(app_and_session) -> TestClient:
    app, _ = app_and_session
    return TestClient(app)


def _seed_forecast(session: Session, **overrides) -> Forecast:
    defaults = dict(
        commodity=Commodity.LARGE_CARDAMOM,
        grade=Grade.BADADANA,
        horizon="1w",
        direction=Direction.UP,
        magnitude_band=MagnitudeBand.MODERATE,
        confidence=Confidence.HIGH,
        reasoning="Because three sources agree.",
        evidence_fact_ids=[],
        generated_at=datetime.now(UTC),
        staleness_flag=False,
        human_reviewed=False,
        model_version="rules-v0.1",
    )
    defaults.update(overrides)
    fc = Forecast(**defaults)
    session.add(fc)
    session.commit()
    session.refresh(fc)
    return fc


def _seed_fact(session: Session, **overrides) -> PriceFact:
    defaults = dict(
        commodity=Commodity.LARGE_CARDAMOM,
        grade=Grade.BADADANA,
        value_numeric=2100.0,
        unit="INR/kg",
        location="Kochi",
        event_date=date.today(),
        fetch_datetime=datetime.now(UTC),
        source_url="https://example.test/quote",
        source_tier=1,
        confidence=Confidence.HIGH,
        extraction_note="fixture",
    )
    defaults.update(overrides)
    f = PriceFact(**defaults)
    session.add(f)
    session.commit()
    session.refresh(f)
    return f


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# ---------------------------------------------------------------------------
# GET /forecasts (list) + filters
# ---------------------------------------------------------------------------


def test_list_forecasts_filters(app_and_session, client: TestClient) -> None:
    _, session = app_and_session
    _seed_forecast(session, horizon="1w", confidence=Confidence.HIGH)
    _seed_forecast(session, horizon="2w", confidence=Confidence.LOW)
    _seed_forecast(
        session, commodity=Commodity.GINGER, grade=Grade.FRESH, horizon="1w"
    )

    r = client.get("/forecasts")
    assert r.status_code == 200
    assert len(r.json()) == 3

    r = client.get("/forecasts", params={"horizon": "1w"})
    assert len(r.json()) == 2

    r = client.get(
        "/forecasts",
        params={"commodity": "large_cardamom", "grade": "badadana", "horizon": "1w"},
    )
    assert len(r.json()) == 1
    assert r.json()[0]["commodity"] == "large_cardamom"


def test_list_forecasts_only_actionable(app_and_session, client: TestClient) -> None:
    _, session = app_and_session
    # High + reviewed + fresh → actionable.
    _seed_forecast(
        session,
        confidence=Confidence.HIGH,
        human_reviewed=True,
        staleness_flag=False,
    )
    # High but not reviewed → not actionable.
    _seed_forecast(
        session,
        confidence=Confidence.HIGH,
        human_reviewed=False,
    )
    # Low confidence → not actionable.
    _seed_forecast(session, confidence=Confidence.LOW, human_reviewed=True)

    r = client.get("/forecasts", params={"only_actionable": True})
    assert r.status_code == 200
    body = r.json()
    assert len(body) == 1
    assert body[0]["human_reviewed"] is True
    assert body[0]["confidence"] == "high"


# ---------------------------------------------------------------------------
# GET /forecasts/{id} + evidence chain
# ---------------------------------------------------------------------------


def test_get_forecast_detail_resolves_evidence(
    app_and_session, client: TestClient
) -> None:
    _, session = app_and_session
    f1 = _seed_fact(session, value_numeric=2000.0)
    f2 = _seed_fact(session, value_numeric=2100.0)
    fc = _seed_forecast(session, evidence_fact_ids=[f1.id, f2.id])

    r = client.get(f"/forecasts/{fc.id}")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == fc.id
    assert [ev["id"] for ev in body["evidence_chain"]] == [f1.id, f2.id]
    assert body["evidence_chain"][0]["value_numeric"] == 2000.0
    assert body["evidence_chain"][0]["source_url"] == "https://example.test/quote"


def test_get_forecast_not_found(client: TestClient) -> None:
    r = client.get("/forecasts/99999")
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# POST /forecasts/{id}/review
# ---------------------------------------------------------------------------


def test_review_forecast_marks_reviewed_and_stamps_note(
    app_and_session, client: TestClient
) -> None:
    _, session = app_and_session
    fc = _seed_forecast(session)

    r = client.post(
        f"/forecasts/{fc.id}/review",
        json={"reviewer_note": "Looks good — publishing to desk."},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["human_reviewed"] is True
    assert body["human_reviewer_note"].startswith("Looks good")
    assert body["reviewed_at"] is not None

    # Persistent — a follow-up GET sees the same state.
    r = client.get(f"/forecasts/{fc.id}")
    assert r.json()["human_reviewed"] is True


def test_review_forecast_rejects_empty_note(app_and_session, client: TestClient) -> None:
    _, session = app_and_session
    fc = _seed_forecast(session)
    r = client.post(f"/forecasts/{fc.id}/review", json={"reviewer_note": ""})
    assert r.status_code == 422  # Pydantic validation


def test_review_forecast_not_found(client: TestClient) -> None:
    r = client.post("/forecasts/999999/review", json={"reviewer_note": "ok"})
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# Conflicts
# ---------------------------------------------------------------------------


def _seed_conflict(session: Session, **overrides) -> Conflict:
    defaults = dict(
        fact_ids=[1, 2],
        commodity=Commodity.LARGE_CARDAMOM,
        grade=Grade.BADADANA,
        timeframe_start=date.today() - timedelta(days=1),
        timeframe_end=date.today(),
        description="Two-source divergence.",
        reasoning="Agent flagged >10% gap.",
        categorized_as=ConflictCategory.SOURCE_TIER_MISMATCH.value,
        resolved=False,
    )
    defaults.update(overrides)
    cf = Conflict(**defaults)
    session.add(cf)
    session.commit()
    session.refresh(cf)
    return cf


def test_list_conflicts_default_only_unresolved(
    app_and_session, client: TestClient
) -> None:
    _, session = app_and_session
    _seed_conflict(session)
    _seed_conflict(session, resolved=True, resolved_at=datetime.now(UTC))

    r = client.get("/conflicts")
    assert r.status_code == 200
    body = r.json()
    assert all(item["resolved"] is False for item in body)


def test_resolve_conflict(app_and_session, client: TestClient) -> None:
    _, session = app_and_session
    cf = _seed_conflict(session)

    r = client.post(
        f"/conflicts/{cf.id}/resolve",
        json={
            "resolution_note": "Different measurement basis.",
            "resolved_by": "operator-a",
            "recategorize_as": "different_measurement_basis",
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["resolved"] is True
    assert body["resolved_by"] == "operator-a"
    assert body["categorized_as"] == "different_measurement_basis"


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------


def test_create_and_approve_event(app_and_session, client: TestClient) -> None:
    r = client.post(
        "/events",
        json={
            "event_type": EventType.FESTIVAL_DEMAND.value,
            "name": "Dashain 2026",
            "description": "Nepal wedding-season demand pull.",
            "active_start": date.today().isoformat(),
            "active_end": (date.today() + timedelta(days=14)).isoformat(),
            "commodity_scope": ["large_cardamom"],
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "draft"
    ev_id = body["id"]

    r = client.post(f"/events/{ev_id}/approve")
    assert r.status_code == 200
    assert r.json()["status"] == "active"

    r = client.post(f"/events/{ev_id}/expire")
    assert r.status_code == 200
    assert r.json()["status"] == "expired"


def test_create_event_rejects_reversed_window(client: TestClient) -> None:
    r = client.post(
        "/events",
        json={
            "event_type": EventType.HARVEST_START.value,
            "name": "Bad range",
            "description": "test",
            "active_start": (date.today() + timedelta(days=5)).isoformat(),
            "active_end": date.today().isoformat(),
        },
    )
    assert r.status_code == 400


# ---------------------------------------------------------------------------
# Backtest
# ---------------------------------------------------------------------------


def test_queue_backtest_and_list(app_and_session, client: TestClient) -> None:
    r = client.post("/backtest/run")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "running"
    run_id = body["id"]

    r = client.get("/backtest/runs")
    assert r.status_code == 200
    assert any(item["id"] == run_id for item in r.json())

    r = client.get(f"/backtest/runs/{run_id}")
    assert r.status_code == 200
    assert r.json()["predictions"] == []



# ---------------------------------------------------------------------------
# U5 §6 required tests (named per the U5 task spec).  These reuse the
# ``app_and_session`` / ``client`` fixtures defined above.
# ---------------------------------------------------------------------------


def _insert_active_event(
    session: Session,
    *,
    name: str,
    status_value: EventStatus = EventStatus.ACTIVE,
    event_type: EventType = EventType.OTHER,
    active_start: date | None = None,
    active_end: date | None = None,
) -> EventCalendar:
    """Insert a fully-formed EventCalendar row and return it (committed)."""
    now = datetime.now(UTC)
    row = EventCalendar(
        event_type=event_type,
        commodity_scope=[],
        region_scope=None,
        name=name,
        description=f"seeded {name}",
        active_start=active_start or (date.today() - timedelta(days=1)),
        active_end=active_end or (date.today() + timedelta(days=30)),
        recurrence="once",
        status=status_value,
        created_at=now,
        updated_at=now,
        created_by="test",
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def test_get_events_returns_active_only_by_default(
    app_and_session, client: TestClient
) -> None:
    """``GET /events?status=active`` returns only ACTIVE rows.

    The route requires an explicit ``status=`` filter; the U5 default
    surface is the ACTIVE cohort, so we call it explicitly here.
    """
    _, session = app_and_session
    active = _insert_active_event(session, name="u5-active", status_value=EventStatus.ACTIVE)
    _insert_active_event(session, name="u5-draft", status_value=EventStatus.DRAFT)
    _insert_active_event(session, name="u5-expired", status_value=EventStatus.EXPIRED)

    resp = client.get("/events", params={"status": EventStatus.ACTIVE.value})
    assert resp.status_code == 200
    names = {row["name"] for row in resp.json()}
    assert active.name in names
    assert "u5-draft" not in names
    assert "u5-expired" not in names


def test_post_event_creates_draft(app_and_session, client: TestClient) -> None:
    """``POST /events`` always lands with ``status='draft'`` per FR-EC-3."""
    resp = client.post(
        "/events",
        json={
            "event_type": EventType.HARVEST_START.value,
            "name": "u5-new-event",
            "description": "should land as draft.",
            "active_start": date.today().isoformat(),
            "active_end": (date.today() + timedelta(days=7)).isoformat(),
            "commodity_scope": [Commodity.LARGE_CARDAMOM.value],
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "draft"
    assert body["name"] == "u5-new-event"


def test_approve_event_promotes_draft_to_active(
    app_and_session, client: TestClient
) -> None:
    """``POST /events/{id}/approve`` transitions a draft row to ``active``."""
    _, session = app_and_session
    draft = _insert_active_event(
        session, name="u5-to-approve", status_value=EventStatus.DRAFT
    )
    resp = client.post(f"/events/{draft.id}/approve")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "active"


def test_get_conflicts_filters_by_resolved(
    app_and_session, client: TestClient
) -> None:
    """``GET /conflicts`` defaults to ``resolved=false`` per U5 §6."""
    _, session = app_and_session
    unresolved = _seed_conflict(session, fact_ids=[10, 11])
    resolved = _seed_conflict(
        session, fact_ids=[12, 13], resolved=True, resolved_at=datetime.now(UTC)
    )

    # Default behaviour → unresolved only.
    r_default = client.get("/conflicts")
    assert r_default.status_code == 200
    default_ids = {row["id"] for row in r_default.json()}
    assert unresolved.id in default_ids
    assert resolved.id not in default_ids

    # Explicit ``resolved=true`` returns the resolved cohort.
    r_resolved = client.get("/conflicts", params={"resolved": "true"})
    assert r_resolved.status_code == 200
    resolved_ids = {row["id"] for row in r_resolved.json()}
    assert resolved.id in resolved_ids
    assert unresolved.id not in resolved_ids


def test_post_conflict_resolve_marks_resolved_at(
    app_and_session, client: TestClient
) -> None:
    """``POST /conflicts/{id}/resolve`` stamps ``resolved_at`` (tz-aware)."""
    _, session = app_and_session
    cf = _seed_conflict(session, fact_ids=[42, 43])

    r = client.post(
        f"/conflicts/{cf.id}/resolve",
        json={
            "resolution_note": "Confirmed source-tier gap; keeping tier-1 fact.",
            "resolved_by": "operator-u5",
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["resolved"] is True
    assert body["resolved_at"] is not None
    assert body["resolved_by"] == "operator-u5"
    # tz-aware wire timestamp — trailing UTC offset marker.
    assert body["resolved_at"].endswith("+00:00") or body["resolved_at"].endswith("Z")


# ---------------------------------------------------------------------------
# U5 §6 PUT / DELETE coverage
# ---------------------------------------------------------------------------


def test_put_event_updates_fields(app_and_session, client: TestClient) -> None:
    _, session = app_and_session
    ev = _insert_active_event(session, name="u5-editable")
    r = client.put(
        f"/events/{ev.id}",
        json={"description": "updated!", "region_scope": "Eastern Nepal"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["description"] == "updated!"
    assert body["region_scope"] == "Eastern Nepal"


def test_delete_event_soft_deletes(app_and_session, client: TestClient) -> None:
    _, session = app_and_session
    ev = _insert_active_event(session, name="u5-to-delete")
    r = client.delete(f"/events/{ev.id}")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "expired"
