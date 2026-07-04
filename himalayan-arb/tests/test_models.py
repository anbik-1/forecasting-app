"""Unit tests for the SQLAlchemy 2 models defined in ``shared/models.py``.

Every test runs against an ephemeral SQLite database (in-memory or a fresh
temp file per test), so the suite has zero external dependencies and can run
inside CI or Cloud9 without any Postgres available.

If ``tests/conftest.py`` provides a ``test_config`` fixture (owned by P1), we
still create our own SQLite session locally — that keeps this module
completely self-contained so nothing in test_models depends on the state of a
sibling package.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session, sessionmaker

from shared.models import (
    Base,
    ClaimType,
    Commodity,
    Confidence,
    Direction,
    Forecast,
    Grade,
    GradeTaxonomy,
    IngestionRun,
    MagnitudeBand,
    PriceFact,
    SourceRegistry,
)
from shared.seed_data import (
    SEED_ALL,
    SPICES_BOARD_SOURCE_NAME,
    seed_grade_taxonomy,
    seed_sources_registry,
)


# ---------------------------------------------------------------------------
# Fixtures — pure SQLite, no dependency on P1's conftest.
# ---------------------------------------------------------------------------


@pytest.fixture()
def sqlite_engine(tmp_path):
    """Return a fresh SQLite engine backed by a temp file, with FKs enforced.

    SQLite disables foreign key enforcement by default; we enable it via
    ``PRAGMA foreign_keys=ON`` so tests exercise the real constraint graph.
    """
    db_path = tmp_path / "test_himalayan_arb.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def session(sqlite_engine) -> Session:
    """Yield a fresh session bound to the per-test SQLite engine."""
    factory = sessionmaker(
        bind=sqlite_engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        future=True,
    )
    sess = factory()
    try:
        yield sess
    finally:
        sess.close()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_valid_price_fact(**overrides) -> PriceFact:
    """Build a fully populated ``PriceFact`` with sensible defaults."""
    defaults: dict = {
        "commodity": Commodity.LARGE_CARDAMOM,
        "grade": Grade.BADADANA,
        "form": "dried",
        "claim_type": ClaimType.PRICE,
        "value_numeric": Decimal("1250.50"),
        "unit": "INR/kg",
        "location": "Siliguri",
        "event_date": date(2026, 7, 3),
        "fetch_datetime": datetime(2026, 7, 4, 6, 30, tzinfo=timezone.utc),
        "source_url": "https://www.indianspices.com/marketing/price/domestic/daily-price.html",
        "source_tier": 1,
        "confidence": Confidence.HIGH,
        "extraction_note": "Parsed from HTML row 3.",
    }
    defaults.update(overrides)
    return PriceFact(**defaults)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_create_price_fact(session: Session) -> None:
    """Insert one PriceFact, retrieve it, verify every field round-trips."""
    fact = _make_valid_price_fact()
    session.add(fact)
    session.commit()

    fetched = session.execute(select(PriceFact)).scalar_one()

    assert fetched.id is not None
    assert fetched.commodity is Commodity.LARGE_CARDAMOM
    assert fetched.grade is Grade.BADADANA
    assert fetched.form == "dried"
    assert fetched.claim_type is ClaimType.PRICE
    assert fetched.value_numeric == Decimal("1250.50")
    assert fetched.unit == "INR/kg"
    assert fetched.location == "Siliguri"
    assert fetched.event_date == date(2026, 7, 3)
    assert fetched.source_url.startswith("https://")
    assert fetched.source_tier == 1
    assert fetched.confidence is Confidence.HIGH
    assert fetched.extraction_note == "Parsed from HTML row 3."
    # Timestamps auto-populated.
    assert fetched.created_at is not None
    assert fetched.updated_at is not None


def test_price_fact_grade_enum_constraint(session: Session) -> None:
    """Assigning an invalid grade string must raise (validated at flush)."""
    # SQLAlchemy's Enum(validate_strings=True) rejects unknown strings when
    # binding; passing a raw invalid string surfaces as StatementError /
    # LookupError.  We accept either as long as the row is *not* persisted.
    fact = _make_valid_price_fact()
    # Force a raw invalid value past the Python enum layer.
    fact.grade = "not_a_real_grade"  # type: ignore[assignment]
    session.add(fact)

    with pytest.raises((StatementError, LookupError, ValueError)):
        session.flush()

    session.rollback()
    # And nothing should have been persisted.
    assert session.execute(select(PriceFact)).scalar_one_or_none() is None


def test_price_fact_source_tier_check_constraint(session: Session) -> None:
    """source_tier=6 must be rejected by the DB CHECK constraint."""
    fact = _make_valid_price_fact(source_tier=6)
    session.add(fact)
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()

    # Boundary: tier=5 must succeed.
    ok_fact = _make_valid_price_fact(source_tier=5)
    session.add(ok_fact)
    session.commit()
    assert ok_fact.id is not None


def test_forecast_evidence_fact_ids_json(session: Session) -> None:
    """``evidence_fact_ids`` (JSON column) round-trips a list of ints."""
    # Insert some PriceFacts to have realistic ids.
    facts = [_make_valid_price_fact(event_date=date(2026, 7, i)) for i in (1, 2, 3)]
    session.add_all(facts)
    session.flush()
    ids = [f.id for f in facts]
    assert all(isinstance(i, int) for i in ids)

    forecast = Forecast(
        commodity=Commodity.LARGE_CARDAMOM,
        grade=Grade.BADADANA,
        horizon="1w",
        direction=Direction.UP,
        magnitude_band=MagnitudeBand.MODERATE,
        confidence=Confidence.MEDIUM,
        reasoning="Rising Spices Board Badadana prices 3 consecutive days.",
        evidence_fact_ids=ids,
        generated_at=datetime(2026, 7, 4, 6, 45, tzinfo=timezone.utc),
        model_version="rules-v0.1",
    )
    session.add(forecast)
    session.commit()

    fetched = session.execute(select(Forecast)).scalar_one()
    assert fetched.evidence_fact_ids == ids
    assert all(isinstance(i, int) for i in fetched.evidence_fact_ids)
    assert fetched.staleness_flag is False
    assert fetched.human_reviewed is False


def test_grade_taxonomy_uniqueness(session: Session) -> None:
    """Duplicate (commodity, grade) rows in grade_taxonomy must be rejected."""
    row1 = GradeTaxonomy(
        commodity=Commodity.LARGE_CARDAMOM,
        grade=Grade.BADADANA,
        display_name="Badadana",
        description="Large-grain India-side.",
        typical_price_rank=1,
    )
    session.add(row1)
    session.commit()

    row2 = GradeTaxonomy(
        commodity=Commodity.LARGE_CARDAMOM,
        grade=Grade.BADADANA,
        display_name="Badadana (dup)",
        description="Should be rejected.",
        typical_price_rank=1,
    )
    session.add(row2)
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_seed_grade_taxonomy_idempotent(session: Session) -> None:
    """Running the grade-taxonomy seeder twice yields identical row count."""
    inserted_first = seed_grade_taxonomy(session)
    session.commit()
    assert inserted_first > 0
    count_first = session.execute(select(GradeTaxonomy)).all()

    inserted_second = seed_grade_taxonomy(session)
    session.commit()
    assert inserted_second == 0
    count_second = session.execute(select(GradeTaxonomy)).all()

    assert len(count_first) == len(count_second) == inserted_first
    # And spot-check content: MVP-Zero must include Badadana + Chotadana.
    names = {
        (row.commodity, row.grade)
        for row in session.execute(select(GradeTaxonomy)).scalars()
    }
    assert (Commodity.LARGE_CARDAMOM, Grade.BADADANA) in names
    assert (Commodity.LARGE_CARDAMOM, Grade.CHOTADANA) in names
    assert (Commodity.LARGE_CARDAMOM, Grade.BOLD) in names


def test_seed_sources_registry_idempotent(session: Session) -> None:
    """The sources_registry seeder is idempotent and inserts all 4 sources."""
    inserted_first = seed_sources_registry(session)
    session.commit()
    # Post-Unit-3-expansion: Spices Board + Agmarknet + Kathmandu Post + Kalimati.
    assert inserted_first == 4

    inserted_second = seed_sources_registry(session)
    session.commit()
    assert inserted_second == 0

    row = session.execute(
        select(SourceRegistry).where(
            SourceRegistry.name == SPICES_BOARD_SOURCE_NAME
        )
    ).scalar_one()
    assert row.tier == 1
    assert row.domain == "indianspices.com"
    assert row.poll_frequency_hours == 24
    assert row.enabled is True
    assert Commodity.LARGE_CARDAMOM.value in row.commodity_relevance


def test_seed_all_wires_both(session: Session) -> None:
    """``SEED_ALL`` returns per-seeder insert counts and is itself idempotent."""
    first = SEED_ALL(session)
    session.commit()
    assert first["grade_taxonomy"] > 0
    assert first["sources_registry"] == 4

    second = SEED_ALL(session)
    session.commit()
    assert second == {"grade_taxonomy": 0, "sources_registry": 0}


def test_price_fact_supersedes_self_reference(session: Session) -> None:
    """A corrected PriceFact can be pointed at by an older row via superseded_by."""
    old = _make_valid_price_fact(
        value_numeric=Decimal("1000.00"),
        extraction_note="Original reading.",
    )
    session.add(old)
    session.flush()

    new = _make_valid_price_fact(
        value_numeric=Decimal("1250.50"),
        extraction_note="Corrected reading.",
    )
    session.add(new)
    session.flush()

    old.superseded_by_id = new.id
    session.commit()

    fetched_old = session.get(PriceFact, old.id)
    assert fetched_old is not None
    assert fetched_old.superseded_by is not None
    assert fetched_old.superseded_by.id == new.id
    assert fetched_old.superseded_by.value_numeric == Decimal("1250.50")


def test_ingestion_run_defaults(session: Session) -> None:
    """IngestionRun auto-populates status='running', correlation_id, started_at."""
    # Seed a source first.
    seed_sources_registry(session)
    session.commit()
    source = session.execute(
        select(SourceRegistry).where(
            SourceRegistry.name == SPICES_BOARD_SOURCE_NAME
        )
    ).scalar_one()

    run = IngestionRun(source_id=source.id)
    session.add(run)
    session.commit()

    fetched = session.execute(select(IngestionRun)).scalar_one()
    assert fetched.status == "running"
    assert fetched.facts_extracted == 0
    assert fetched.correlation_id  # UUID string
    assert len(fetched.correlation_id) == 36
    assert fetched.started_at is not None


def test_ingestion_run_status_check_constraint(session: Session) -> None:
    """Invalid status value must be rejected by the CHECK constraint."""
    seed_sources_registry(session)
    session.commit()
    source = session.execute(
        select(SourceRegistry).where(
            SourceRegistry.name == SPICES_BOARD_SOURCE_NAME
        )
    ).scalar_one()

    run = IngestionRun(source_id=source.id, status="not-a-status")
    session.add(run)
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_forecast_horizon_check_constraint(session: Session) -> None:
    """Only the four documented horizons are accepted."""
    for horizon in ("1w", "2w", "1m", "3m"):
        f = Forecast(
            commodity=Commodity.LARGE_CARDAMOM,
            grade=Grade.BADADANA,
            horizon=horizon,
            direction=Direction.STABLE,
            magnitude_band=None,
            confidence=Confidence.LOW,
            reasoning="test",
            evidence_fact_ids=[],
            generated_at=datetime.now(timezone.utc),
            model_version="rules-v0.1",
        )
        session.add(f)
    session.commit()

    bad = Forecast(
        commodity=Commodity.LARGE_CARDAMOM,
        grade=Grade.BADADANA,
        horizon="6m",  # not permitted
        direction=Direction.STABLE,
        magnitude_band=None,
        confidence=Confidence.LOW,
        reasoning="test",
        evidence_fact_ids=[],
        generated_at=datetime.now(timezone.utc),
        model_version="rules-v0.1",
    )
    session.add(bad)
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()
