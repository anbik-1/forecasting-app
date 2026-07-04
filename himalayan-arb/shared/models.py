"""SQLAlchemy 2.0 declarative models for himalayan-arb.

This module is the single source of truth for the persisted data schema.
All models use the SQLAlchemy 2.0 typed-attribute style (``Mapped[T]`` +
``mapped_column(...)``) — never the legacy 1.x ``Column()`` API.

Portability
-----------
The schema is written to run unchanged on both SQLite (MVP-Zero local dev)
and PostgreSQL 16 (production).  To keep the two dialects in lock-step we:

* Use portable column types only (``String``, ``Integer``, ``BigInteger``,
  ``SmallInteger``, ``Numeric``, ``Text``, ``Boolean``, ``Date``,
  ``DateTime(timezone=True)``, ``JSON``).
* Use ``sqlalchemy.Enum(..., native_enum=False, create_constraint=True)`` so
  enums land as ``VARCHAR + CHECK`` on both engines (Postgres native ``ENUM``
  types cause painful migrations; we intentionally avoid them).
* Emit explicit :class:`~sqlalchemy.schema.CheckConstraint` clauses for range
  invariants (e.g. ``source_tier BETWEEN 1 AND 5``).
* Emit explicit composite indexes so query planners on both engines can use
  them (``ix_price_facts_commodity_grade_event_date``).

Datetime discipline
-------------------
Every timestamp column is ``DateTime(timezone=True)`` and defaults to
``datetime.now(timezone.utc)``.  We store timezone-aware UTC everywhere and
convert at the presentation layer only.  Naive datetimes are a bug.

Immutability trail
------------------
Some ledger tables (currently just ``price_facts``) support a
``superseded_by_id`` self-referential foreign key so corrections can be
recorded without destroying the original row (per D-11 / architecture §7:
"Never silently overwrite").  The FK is enforced at the DB layer.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime, timezone
from typing import Any, ClassVar

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


# ---------------------------------------------------------------------------
# Portable BigInteger primary key.
#
# SQLite only auto-increments ``INTEGER PRIMARY KEY`` (the ROWID alias);
# ``BIGINT PRIMARY KEY`` on SQLite is treated as a plain non-nullable column
# and yields ``NOT NULL constraint failed`` on insert.  We therefore keep
# ``BigInteger`` for Postgres/MySQL but silently swap to ``Integer`` on SQLite
# so the ROWID alias kicks in.  Application code sees ``Mapped[int]`` either way.
# ---------------------------------------------------------------------------
_BigIntPK = BigInteger().with_variant(Integer(), "sqlite")


# ---------------------------------------------------------------------------
# Enums (Python-side; stored as VARCHAR + CHECK for portability)
# ---------------------------------------------------------------------------


class Commodity(str, enum.Enum):
    """Commodities tracked by himalayan-arb.

    MVP-Zero is cardamom-only; ginger and broom grass are reserved for
    future sprints but declared now so we never need a destructive enum
    migration to add them.
    """

    LARGE_CARDAMOM = "large_cardamom"
    GINGER = "ginger"
    BROOM_GRASS = "broom_grass"


class Grade(str, enum.Enum):
    """Grade / quality tier for a commodity.

    Cardamom Nepal-side grades: ``BOLD``, ``JUMBO_JET``, ``ORDINARY``.
    Cardamom India-side grades: ``BADADANA`` (large-grain),
    ``CHOTADANA`` (small-grain) — these are what Spices Board India reports.
    Ginger grades: ``FRESH`` (Kacho Aduwa), ``DRIED`` (Sutho).
    ``UNSPECIFIED`` is the universal fallback for facts that do not carry
    a grade signal (e.g. policy events, aggregate exports).
    """

    # Cardamom Nepal-side
    BOLD = "bold"
    JUMBO_JET = "jumbo_jet"
    ORDINARY = "ordinary"
    # Cardamom India-side
    BADADANA = "badadana"
    CHOTADANA = "chotadana"
    # Ginger
    FRESH = "fresh"
    DRIED = "dried"
    # Universal fallback
    UNSPECIFIED = "unspecified"


class ClaimType(str, enum.Enum):
    """What kind of fact a ``price_facts`` row represents.

    ``PRICE`` — numeric price observation (default).
    ``VOLUME`` — numeric volume / arrival observation.
    ``POLICY_EVENT`` — qualitative event (e.g. export ban, quota change).
    ``PRODUCTION_ESTIMATE`` — forward-looking production forecast.
    """

    PRICE = "price"
    VOLUME = "volume"
    POLICY_EVENT = "policy_event"
    PRODUCTION_ESTIMATE = "production_estimate"


class Confidence(str, enum.Enum):
    """Coarse confidence bucket applied at ingestion and at forecast time."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Direction(str, enum.Enum):
    """Directional forecast outcome.

    ``INSUFFICIENT_SIGNAL`` is a first-class citizen — better than
    pretending we have a signal we don't.
    """

    UP = "up"
    DOWN = "down"
    STABLE = "stable"
    INSUFFICIENT_SIGNAL = "insufficient_signal"


class MagnitudeBand(str, enum.Enum):
    """Coarse magnitude band for a directional forecast."""

    SLIGHT = "slight"
    MODERATE = "moderate"
    SHARP = "sharp"


# Portable SQLAlchemy Enum helper — VARCHAR + CHECK on both SQLite & Postgres.
def _portable_enum(enum_cls: type[enum.Enum], name: str) -> SAEnum:
    """Return a SQLAlchemy ``Enum`` bound to a Python enum, stored as VARCHAR.

    Using ``native_enum=False`` avoids Postgres CREATE TYPE statements (which
    are painful to migrate) and produces identical DDL on SQLite and Postgres.
    ``values_callable`` ensures the string ``.value`` (e.g. ``'up'``) is what
    lands in the database, not the Python member name (``'UP'``).
    """
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        length=32,
        values_callable=lambda cls: [m.value for m in cls],
    )


# ---------------------------------------------------------------------------
# Declarative base + shared timestamp mixin
# ---------------------------------------------------------------------------


def _utcnow() -> datetime:
    """Return the current UTC time as a timezone-aware ``datetime``."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Declarative base for every himalayan-arb ORM model.

    Subclasses MUST set ``__tablename__`` explicitly (no implicit naming) and
    SHOULD define ``__repr__`` for debugging.
    """

    # Naming convention makes Alembic-generated constraint names deterministic
    # on both SQLite and Postgres.
    metadata_naming_convention: ClassVar[dict[str, str]] = {
        "ix": "ix_%(column_0_label)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }


Base.metadata.naming_convention = Base.metadata_naming_convention  # type: ignore[assignment]


class _TimestampMixin:
    """Adds ``created_at`` / ``updated_at`` columns to a model."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        nullable=False,
        doc="Row creation timestamp (UTC, tz-aware).",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        onupdate=_utcnow,
        nullable=False,
        doc="Last-modified timestamp (UTC, tz-aware).",
    )


# ---------------------------------------------------------------------------
# price_facts — the primary evidence ledger
# ---------------------------------------------------------------------------


class PriceFact(_TimestampMixin, Base):
    """A single observed fact about a commodity — usually a price, sometimes
    a volume or a qualitative policy event.

    This is the append-only evidence ledger.  Corrections are made by
    inserting a new row and pointing ``superseded_by_id`` from the old row
    to the new one.  Rows are **never** deleted or updated in place (that
    invariant is enforced by the extraction / ingestion layer; the DB only
    provides the trail).

    A single row can be qualitative (``value_numeric`` NULL) — for example
    "DGFT extended the cardamom import quota" — as long as ``claim_type``
    and ``extraction_note`` capture the semantics.
    """

    __tablename__ = "price_facts"

    id: Mapped[int] = mapped_column(_BigIntPK, primary_key=True, autoincrement=True)

    commodity: Mapped[Commodity] = mapped_column(
        _portable_enum(Commodity, "commodity_enum"),
        nullable=False,
        index=True,
        doc="Which commodity this fact is about.",
    )
    grade: Mapped[Grade] = mapped_column(
        _portable_enum(Grade, "grade_enum"),
        nullable=False,
        default=Grade.UNSPECIFIED,
        index=True,
        doc="Commodity grade; ``UNSPECIFIED`` when the source is silent.",
    )
    form: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
        doc="Optional form descriptor (e.g. 'fresh', 'dried', 'processed').",
    )
    claim_type: Mapped[ClaimType] = mapped_column(
        _portable_enum(ClaimType, "claim_type_enum"),
        nullable=False,
        default=ClaimType.PRICE,
        doc="Kind of fact this row asserts.",
    )
    value_numeric: Mapped[float | None] = mapped_column(
        Numeric(18, 4),
        nullable=True,
        doc="Numeric value; NULL for qualitative facts (policy events).",
    )
    unit: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
        doc="Unit of ``value_numeric`` (e.g. 'INR/kg', 'NPR/kg', 'INR/quintal').",
    )
    location: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        doc="Market / district / border-point where the fact was observed.",
    )
    event_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
        doc="Date the fact is *about* (may precede ``fetch_datetime``).",
    )
    fetch_datetime: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        index=True,
        doc="When we fetched this fact from its upstream source (UTC).",
    )
    source_url: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        doc="Canonical URL of the upstream source document.",
    )
    source_tier: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        doc="Trust tier of the source (1=official, 5=blog/rumour).",
    )
    confidence: Mapped[Confidence] = mapped_column(
        _portable_enum(Confidence, "confidence_enum"),
        nullable=False,
        doc="Confidence in the fact at ingestion time.",
    )
    extraction_note: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        doc="Free-form provenance / reconciliation note.",
    )
    superseded_by_id: Mapped[int | None] = mapped_column(
        _BigIntPK,
        ForeignKey("price_facts.id", name="fk_price_facts_superseded_by_id"),
        nullable=True,
        doc="If corrected, points at the newer fact that replaces this one.",
    )

    # Self-referential relationship for reconciliation trail traversal.
    superseded_by: Mapped["PriceFact | None"] = relationship(
        "PriceFact",
        remote_side="PriceFact.id",
        foreign_keys=[superseded_by_id],
        post_update=True,
    )

    __table_args__ = (
        CheckConstraint(
            "source_tier >= 1 AND source_tier <= 5",
            name="source_tier_range",
        ),
        Index(
            "ix_price_facts_commodity_grade_event_date",
            "commodity",
            "grade",
            "event_date",
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover - trivial
        return (
            f"<PriceFact id={self.id} commodity={self.commodity} "
            f"grade={self.grade} event_date={self.event_date} "
            f"value={self.value_numeric} {self.unit}>"
        )


# ---------------------------------------------------------------------------
# sources_registry — every upstream ingestion source
# ---------------------------------------------------------------------------


class SourceRegistry(_TimestampMixin, Base):
    """One row per configured upstream source (scraper endpoint, API, etc.).

    Ingestion agents SELECT enabled rows for their commodity, honour the
    ``poll_frequency_hours`` cadence, and stamp ``last_fetched_at`` /
    ``last_success_at`` / ``last_error`` after every run.
    """

    __tablename__ = "sources_registry"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        unique=True,
        doc="Human-readable source name (must be unique).",
    )
    domain: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        doc="Registrable domain (e.g. 'indianspices.com'); used for rate limits.",
    )
    tier: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        doc="Trust tier 1-5 (1=official, 5=blog/rumour).",
    )
    commodity_relevance: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        doc="List of Commodity.value strings this source is relevant for.",
    )
    poll_frequency_hours: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        doc="Polling cadence in hours; 0 = manual / on-demand only.",
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        doc="Master on/off switch for this source.",
    )
    last_fetched_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        doc="Timestamp of the most recent fetch attempt (success or failure).",
    )
    last_success_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        doc="Timestamp of the most recent successful fetch.",
    )
    last_error: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        doc="Last error message (truncated); NULL after a subsequent success.",
    )

    __table_args__ = (
        CheckConstraint("tier >= 1 AND tier <= 5", name="tier_range"),
        CheckConstraint(
            "poll_frequency_hours >= 0",
            name="poll_frequency_non_negative",
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover - trivial
        return (
            f"<SourceRegistry id={self.id} name={self.name!r} "
            f"tier={self.tier} enabled={self.enabled}>"
        )


# ---------------------------------------------------------------------------
# ingestion_runs — audit trail per source poll
# ---------------------------------------------------------------------------


class IngestionRun(Base):
    """One row per ingestion run against a source.

    Correlates all downstream ``price_facts`` inserted during the run via
    ``correlation_id`` (also stamped into structured logs and any LLM calls).
    """

    __tablename__ = "ingestion_runs"

    id: Mapped[int] = mapped_column(_BigIntPK, primary_key=True, autoincrement=True)
    source_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sources_registry.id", name="fk_ingestion_runs_source_id"),
        nullable=False,
        index=True,
        doc="Which source this run polled.",
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        doc="Run start timestamp (UTC).",
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        doc="Run end timestamp; NULL while the run is in flight.",
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="running",
        doc="One of running | success | failure | partial.",
    )
    facts_extracted: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        doc="Count of ``price_facts`` rows written by this run.",
    )
    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        doc="Full error text on failure; truncated to reasonable length.",
    )
    correlation_id: Mapped[str] = mapped_column(
        String(36),
        nullable=False,
        default=lambda: str(uuid.uuid4()),
        doc="UUID linking this run to log lines and downstream artifacts.",
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('running','success','failure','partial')",
            name="status_valid",
        ),
        CheckConstraint(
            "facts_extracted >= 0",
            name="facts_extracted_non_negative",
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover - trivial
        return (
            f"<IngestionRun id={self.id} source_id={self.source_id} "
            f"status={self.status!r} facts={self.facts_extracted}>"
        )


# ---------------------------------------------------------------------------
# forecasts — output of the forecasting agent
# ---------------------------------------------------------------------------


class Forecast(Base):
    """A single directional forecast for a (commodity, grade, horizon) tuple.

    Every forecast row cites the exact ``price_facts.id`` list it is derived
    from via ``evidence_fact_ids`` — that's how the dashboard renders the
    'why' panel and how we replay old forecasts point-in-time.

    Actionable forecasts (HIGH confidence, or conflict-flagged) route
    through ``human_reviewed`` before publication.
    """

    __tablename__ = "forecasts"

    id: Mapped[int] = mapped_column(_BigIntPK, primary_key=True, autoincrement=True)

    commodity: Mapped[Commodity] = mapped_column(
        _portable_enum(Commodity, "commodity_enum"),
        nullable=False,
        doc="Which commodity the forecast is for.",
    )
    grade: Mapped[Grade] = mapped_column(
        _portable_enum(Grade, "grade_enum"),
        nullable=False,
        doc="Which grade the forecast is for.",
    )
    horizon: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        doc="Forecast horizon: '1w' | '2w' | '1m' | '3m'.",
    )
    direction: Mapped[Direction] = mapped_column(
        _portable_enum(Direction, "direction_enum"),
        nullable=False,
        doc="Directional call: up | down | stable | insufficient_signal.",
    )
    magnitude_band: Mapped[MagnitudeBand | None] = mapped_column(
        _portable_enum(MagnitudeBand, "magnitude_band_enum"),
        nullable=True,
        doc="Coarse magnitude band; NULL when direction=insufficient_signal.",
    )
    confidence: Mapped[Confidence] = mapped_column(
        _portable_enum(Confidence, "confidence_enum"),
        nullable=False,
        doc="Confidence bucket (low | medium | high).",
    )
    reasoning: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        doc="Human-readable explanation surfaced to the operator.",
    )
    evidence_fact_ids: Mapped[list[int]] = mapped_column(
        JSON,
        nullable=False,
        doc="List of ``price_facts.id`` values that support this forecast.",
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        index=True,
        doc="Timestamp when this forecast row was produced.",
    )
    staleness_flag: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        doc="True when supporting evidence has aged past the freshness gate.",
    )
    human_reviewed: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        doc="True once a human operator has approved this forecast.",
    )
    human_reviewer_note: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        doc="Optional operator note left at review time.",
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        doc="Timestamp of the human review action; NULL until reviewed.",
    )
    model_version: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        doc="Version tag of the forecast model (e.g. 'rules-v0.1').",
    )

    __table_args__ = (
        CheckConstraint(
            "horizon IN ('1w','2w','1m','3m')",
            name="horizon_valid",
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover - trivial
        return (
            f"<Forecast id={self.id} {self.commodity}/{self.grade} "
            f"{self.horizon} direction={self.direction} "
            f"confidence={self.confidence}>"
        )


# ---------------------------------------------------------------------------
# grade_taxonomy — reference table describing every (commodity, grade) pair
# ---------------------------------------------------------------------------


class GradeTaxonomy(_TimestampMixin, Base):
    """Reference table: canonical description of each (commodity, grade) pair.

    Populated by :func:`shared.seed_data.seed_grade_taxonomy` at bootstrap
    (idempotent).  Downstream code joins on ``(commodity, grade)`` to render
    display names and rank in the dashboard.
    """

    __tablename__ = "grade_taxonomy"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    commodity: Mapped[Commodity] = mapped_column(
        _portable_enum(Commodity, "commodity_enum"),
        nullable=False,
    )
    grade: Mapped[Grade] = mapped_column(
        _portable_enum(Grade, "grade_enum"),
        nullable=False,
    )
    display_name: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        doc="Human-friendly grade label for the dashboard.",
    )
    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        doc="Full description (source: Journey/07-glossary.md).",
    )
    typical_price_rank: Mapped[int | None] = mapped_column(
        SmallInteger,
        nullable=True,
        doc="1 = typically highest-priced grade within the commodity; NULL for UNSPECIFIED.",
    )

    __table_args__ = (
        UniqueConstraint(
            "commodity",
            "grade",
            name="uq_grade_taxonomy_commodity_grade",
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover - trivial
        return (
            f"<GradeTaxonomy {self.commodity}/{self.grade} "
            f"display={self.display_name!r} rank={self.typical_price_rank}>"
        )


__all__ = [
    # Enums
    "Commodity",
    "Grade",
    "ClaimType",
    "Confidence",
    "Direction",
    "MagnitudeBand",
    # ORM
    "Base",
    "PriceFact",
    "SourceRegistry",
    "IngestionRun",
    "Forecast",
    "GradeTaxonomy",
]
