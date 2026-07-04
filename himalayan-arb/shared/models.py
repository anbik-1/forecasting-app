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


class EventType(str, enum.Enum):
    """Kind of event tracked in :class:`EventCalendar`.

    ``harvest_start`` / ``harvest_end`` — production-side supply events.
    ``festival_demand`` — Hindu / Nepali / regional festivals with a
        documented demand spike.
    ``wedding_season`` — regional wedding-season demand pull (biggest
        cardamom effect).
    ``quarantine_event`` — India-side plant-quarantine or customs
        block (cross-border discretion).
    ``dgft_notice`` — DGFT circular / notification affecting import
        rules on HS 0908 / 0910 / 1401.
    ``weather_anomaly`` — unseasonal rain, hail, drought during a
        sensitive window (curing / harvest).
    ``border_closure`` — physical checkpoint closure (Kakarvitta,
        Panitanki, Nepalgunj).
    ``other`` — catch-all for events that do not fit the above.
    """

    HARVEST_START = "harvest_start"
    HARVEST_END = "harvest_end"
    FESTIVAL_DEMAND = "festival_demand"
    WEDDING_SEASON = "wedding_season"
    QUARANTINE_EVENT = "quarantine_event"
    DGFT_NOTICE = "dgft_notice"
    WEATHER_ANOMALY = "weather_anomaly"
    BORDER_CLOSURE = "border_closure"
    OTHER = "other"


class EventStatus(str, enum.Enum):
    """Publication status of an :class:`EventCalendar` row.

    Newly-drafted rows land as ``DRAFT`` and require explicit human
    approval to promote to ``ACTIVE`` (per FR-EC-3 / FR-EC-4).  Rows
    that pass their window are marked ``EXPIRED`` (soft-delete).
    """

    DRAFT = "draft"
    ACTIVE = "active"
    EXPIRED = "expired"


class ConflictCategory(str, enum.Enum):
    """Reason why two or more price facts are considered in conflict.

    Populated by :class:`reconciliation.agent.ReconciliationAgent`.
    Stored as a ``String(50)`` in the DB (not a portable enum) because
    downstream tooling wants to be able to add new categories without
    a migration, and because the reconciliation agent is the sole
    writer.
    """

    FORMAL_VS_INFORMAL_TRADE = "formal_vs_informal_trade"
    DIFFERENT_MEASUREMENT_BASIS = "different_measurement_basis"
    DIFFERENT_MARKET_LOCATION = "different_market_location"
    STALE_VS_FRESH = "stale_vs_fresh"
    SOURCE_TIER_MISMATCH = "source_tier_mismatch"
    UNKNOWN = "unknown"


# Recurrence value literals for :class:`EventCalendar` (stored as
# a portable ``String(20)`` — not an enum — because we want to let
# operators propose new patterns without a schema migration).
RECURRENCE_ONCE = "once"
RECURRENCE_YEARLY = "yearly"
RECURRENCE_YEARLY_LUNAR_HIJRI = "yearly_lunar_hijri"
VALID_RECURRENCES: frozenset[str] = frozenset(
    (RECURRENCE_ONCE, RECURRENCE_YEARLY, RECURRENCE_YEARLY_LUNAR_HIJRI)
)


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
# articles — raw news / RSS entries pending LLM extraction (Unit 4 input)
# ---------------------------------------------------------------------------


class Article(_TimestampMixin, Base):
    """A news article / RSS entry that mentions a tracked commodity.

    Produced by :mod:`ingestion.kathmandu_post` (Kathmandu Post RSS scraper)
    and any future Tier-2/3 news feeds.  Each row is a *claim candidate*: the
    ingestion layer has established that the entry mentions a commodity of
    interest, but no structured price/policy fact has been extracted yet.
    That extraction is Unit 4's job (LLM Extraction Agent, Sprint 3).

    Idempotency keys:
      * ``source_url`` — the article's canonical URL (unique).
      * ``text_hash`` — sha256 of the concatenated title+summary text; catches
        the case where a site republishes the same story under a new URL.

    ``extracted`` flips to True once Unit 4 processes the article; downstream
    code SELECTs ``WHERE extracted = false`` to find the backlog.
    """

    __tablename__ = "articles"

    id: Mapped[int] = mapped_column(_BigIntPK, primary_key=True, autoincrement=True)
    source_url: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        unique=True,
        doc="Canonical article URL. Unique — same URL never inserted twice.",
    )
    title: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        doc="Article title / RSS <title>.",
    )
    summary: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        doc="Article summary / RSS <description>. May be empty.",
    )
    published_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        doc="Published timestamp reported by the feed (UTC, tz-aware). "
        "May be NULL when the feed omits a date.",
    )
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        doc="When our scraper pulled this entry (UTC).",
    )
    matched_keywords: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        doc="List of commodity keywords the ingestion filter matched.",
    )
    extracted: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        doc="True once Unit 4 (LLM extraction) has processed this article.",
    )
    text_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
        doc="sha256 hex of title+summary; secondary dedupe key.",
    )

    __table_args__ = (
        UniqueConstraint("source_url", name="uq_articles_source_url"),
        UniqueConstraint("text_hash", name="uq_articles_text_hash"),
    )

    def __repr__(self) -> str:  # pragma: no cover - trivial
        return (
            f"<Article id={self.id} url={self.source_url!r} "
            f"extracted={self.extracted}>"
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


# ---------------------------------------------------------------------------
# event_calendar — durable, human-editable calendar of price-relevant events
# ---------------------------------------------------------------------------


class EventCalendar(Base):
    """A durable, editable event that biases forecasts for a window in time.

    Two flavours of rows live here:

    * **Recurring** rows (``recurrence='yearly'`` or ``'yearly_lunar_hijri'``)
      describe the calendar of harvest windows, festivals, and demand
      pulses that repeat annually.  ``active_start`` / ``active_end`` are
      compared MM-DD-wise for ``'yearly'`` recurrence; ``'yearly_lunar_hijri'``
      rows are pre-seeded per Gregorian year (Ramadan shifts ~11 days/yr,
      so we materialise the window rather than converting at query time).
    * **One-off** rows (``recurrence='once'``) capture historical shocks
      (India border blocks, DGFT circulars, price collapses) whose
      literal date window matters for backtests.

    Draft rows (``status=DRAFT``) require explicit approval to promote
    to ``ACTIVE`` — see :func:`backend.routes.events.approve_event`.
    """

    __tablename__ = "event_calendar"

    id: Mapped[int] = mapped_column(_BigIntPK, primary_key=True, autoincrement=True)

    event_type: Mapped[EventType] = mapped_column(
        _portable_enum(EventType, "event_type_enum"),
        nullable=False,
        index=True,
        doc="Kind of event (harvest / festival / policy / weather / border / other).",
    )
    commodity_scope: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        doc="List of Commodity.value strings this event applies to; "
        "empty list = all commodities.",
    )
    region_scope: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
        doc="Free-text region descriptor (e.g. 'Eastern Nepal', "
        "'Panitanki-Kakarvitta corridor'). NULL = no regional scope.",
    )
    name: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
        doc="Short human-readable label surfaced in the dashboard.",
    )
    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        doc="Full description of the event and its expected market effect.",
    )
    active_start: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
        doc="Start of the event window (inclusive).",
    )
    active_end: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        doc="End of the event window (inclusive).",
    )
    recurrence: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="once",
        doc="One of 'once' | 'yearly' | 'yearly_lunar_hijri'.",
    )
    status: Mapped[EventStatus] = mapped_column(
        _portable_enum(EventStatus, "event_status_enum"),
        nullable=False,
        default=EventStatus.DRAFT,
        index=True,
        doc="Publication status; DRAFT rows require explicit approval.",
    )
    source_reference: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        doc="Optional citation (URL or research-doc anchor) for provenance.",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        doc="Row creation timestamp (UTC, tz-aware).",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        onupdate=_utcnow,
        doc="Last-modified timestamp (UTC, tz-aware).",
    )
    created_by: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="system",
        doc="Who created this row ('system' for seed / agent-drafted, else operator id).",
    )

    __table_args__ = (
        CheckConstraint(
            "recurrence IN ('once','yearly','yearly_lunar_hijri')",
            name="recurrence_valid",
        ),
        CheckConstraint(
            "active_end >= active_start",
            name="active_window_ordered",
        ),
        Index(
            "ix_event_calendar_status_active_start",
            "status",
            "active_start",
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover - trivial
        return (
            f"<EventCalendar id={self.id} type={self.event_type} "
            f"name={self.name!r} status={self.status} "
            f"[{self.active_start}..{self.active_end}] rec={self.recurrence!r}>"
        )


# ---------------------------------------------------------------------------
# conflicts — reconciliation-agent output ledger
# ---------------------------------------------------------------------------


class Conflict(Base):
    """A materially-divergent set of price facts flagged for reconciliation.

    Emitted by :class:`reconciliation.agent.ReconciliationAgent` when
    two or more facts for the same (commodity, grade) in the lookback
    window disagree by more than the commodity-specific tolerance
    (10 % cardamom, 15 % ginger, 20 % broom grass).

    The row references the underlying facts by id (JSON list) and
    **never** modifies them.  A human operator resolves the conflict
    by calling ``POST /conflicts/{id}/resolve``.
    """

    __tablename__ = "conflicts"

    id: Mapped[int] = mapped_column(_BigIntPK, primary_key=True, autoincrement=True)

    fact_ids: Mapped[list[int]] = mapped_column(
        JSON,
        nullable=False,
        doc="Ordered list of ``price_facts.id`` involved in the conflict.",
    )
    commodity: Mapped[Commodity] = mapped_column(
        _portable_enum(Commodity, "commodity_enum"),
        nullable=False,
        index=True,
        doc="Commodity common to every fact in ``fact_ids``.",
    )
    grade: Mapped[Grade] = mapped_column(
        _portable_enum(Grade, "grade_enum"),
        nullable=False,
        index=True,
        doc="Grade common to every fact in ``fact_ids``.",
    )
    timeframe_start: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        doc="Earliest ``event_date`` among the involved facts.",
    )
    timeframe_end: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        doc="Latest ``event_date`` among the involved facts.",
    )
    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        doc="Short human-readable description of the divergence.",
    )
    reasoning: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        doc="Full narrative explaining why the agent chose ``categorized_as``.",
    )
    categorized_as: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default=ConflictCategory.UNKNOWN.value,
        index=True,
        doc="One of :class:`ConflictCategory` values.",
    )
    resolved: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        index=True,
        doc="True once a human operator has adjudicated this conflict.",
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        doc="Timestamp of the resolution action; NULL until resolved.",
    )
    resolved_by: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        doc="Operator identifier who resolved this conflict; NULL until resolved.",
    )
    resolution_note: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        doc="Free-form operator note describing the resolution.",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        index=True,
        doc="Row creation timestamp (UTC, tz-aware).",
    )

    __table_args__ = (
        CheckConstraint(
            "timeframe_end >= timeframe_start",
            name="timeframe_ordered",
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover - trivial
        return (
            f"<Conflict id={self.id} {self.commodity}/{self.grade} "
            f"cat={self.categorized_as!r} resolved={self.resolved} "
            f"facts={self.fact_ids}>"
        )


__all__ = [
    # Enums
    "Commodity",
    "Grade",
    "ClaimType",
    "Confidence",
    "Direction",
    "MagnitudeBand",
    "EventType",
    "EventStatus",
    "ConflictCategory",
    # Recurrence literals
    "RECURRENCE_ONCE",
    "RECURRENCE_YEARLY",
    "RECURRENCE_YEARLY_LUNAR_HIJRI",
    "VALID_RECURRENCES",
    # ORM
    "Base",
    "PriceFact",
    "SourceRegistry",
    "IngestionRun",
    "Forecast",
    "GradeTaxonomy",
    "Article",
    "EventCalendar",
    "Conflict",
    "LLMCall",
    "BacktestRun",
    "EventPrediction",
    "AlertSent",
]


# ---------------------------------------------------------------------------
# U9 additions: backtest_runs, event_predictions, alerts_sent.
#
# LLMCall + Conflict + EventCalendar are declared above (owned by
# reconciliation / LLM-cost workers).  We only add here what is genuinely new.
# ---------------------------------------------------------------------------


class LLMCall(Base):
    """Audit row for a single LLM completion attempt (real or mock).

    Every call routed through :class:`shared.llm_client.LLMClient` — the
    real Anthropic client AND :class:`MockAnthropicClient` used in tests —
    persists a row here so operators can reconstruct which prompts drove
    which downstream artefacts.  Rows are append-only.

    ``prompt_hash`` is a truncated SHA-256 hex of ``system + '\\n\\n' + user``.
    Storing the hash (not the raw prompt) keeps this table small and avoids
    accidentally logging any secret material embedded in prompts.
    """

    __tablename__ = "llm_calls"

    id: Mapped[int] = mapped_column(_BigIntPK, primary_key=True, autoincrement=True)
    called_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        index=True,
        doc="When the call was issued (UTC, tz-aware). Canonical timestamp.",
    )
    model: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        doc="Model slug, e.g. 'claude-sonnet-4-6-latest' or 'mock-claude-sonnet-4-6'.",
    )
    prompt_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
        doc="SHA-256 hex digest of the composed prompt (system + '\\n\\n' + user).",
    )
    prompt_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
        doc="Prompt token count reported by the provider; 0 for mocks.",
    )
    completion_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
        doc="Completion token count reported by the provider; 0 for mocks.",
    )
    cost_usd: Mapped[float] = mapped_column(
        Numeric(12, 6),
        nullable=False,
        default=0,
        doc="Estimated USD cost of the call; 0 for mocks.",
    )
    latency_ms: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        doc="Wall-clock latency of the call in milliseconds.",
    )
    success: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        doc="True iff the call returned a schema-valid response.",
    )
    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        doc="Truncated error text on failure; NULL on success.",
    )
    purpose: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        doc="Freeform tag (e.g. 'extraction', 'reconciliation', 'layer_b').",
    )
    correlation_id: Mapped[str | None] = mapped_column(
        String(36),
        nullable=True,
        index=True,
        doc="Correlation UUID linking this call to a run / request.",
    )

    __table_args__ = (
        CheckConstraint("prompt_tokens >= 0", name="prompt_tokens_non_negative"),
        CheckConstraint(
            "completion_tokens >= 0",
            name="completion_tokens_non_negative",
        ),
        CheckConstraint("cost_usd >= 0", name="cost_usd_non_negative"),
        CheckConstraint("latency_ms >= 0", name="latency_ms_non_negative"),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<LLMCall id={self.id} model={self.model} "
            f"tokens={self.prompt_tokens}+{self.completion_tokens} "
            f"cost=${self.cost_usd} success={self.success}>"
        )


class BacktestRun(Base):
    """One backtest execution summary.

    Populated by the backtesting agent; surfaced on the "Backtest Report"
    dashboard tab.
    """

    __tablename__ = "backtest_runs"

    id: Mapped[int] = mapped_column(_BigIntPK, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        index=True,
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="running",
        doc="running | success | failure.",
    )
    hit_rate: Mapped[float | None] = mapped_column(Numeric(6, 4), nullable=True)
    false_positive_rate: Mapped[float | None] = mapped_column(
        Numeric(6, 4),
        nullable=True,
    )
    avg_latency_ms: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    predictions_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ----- U7 additions (backtest harness) -------------------------------- #
    # Additional per-run fields the U7 backtest harness populates.  All are
    # nullable / defaulted for backward compatibility with the pre-U7 rows.
    scenario_id: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        index=True,
        doc="Scenario identifier (e.g. 'historical_shocks_v1'). U7+.",
    )
    model_version: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        doc="Forecast model version tag executed for the run. U7+.",
    )
    layer_b_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        doc="True if LLM Layer B was enabled during the run. U7+.",
    )
    total_events: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        doc="Number of events replayed. Mirrors predictions_total. U7+.",
    )
    hits: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        doc="Count of events where predicted direction matched actual. U7+.",
    )
    false_positives: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        doc="Count of predicted-move events where actual was stable. U7+.",
    )
    avg_latency_days: Mapped[float | None] = mapped_column(
        Numeric(5, 2),
        nullable=True,
        doc="Mean days-to-signal across hit events. U7+.",
    )
    report_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
        default=dict,
        doc="Serialised BacktestRunSummary Pydantic dump. U7+.",
    )
    correlation_id: Mapped[str | None] = mapped_column(
        String(36),
        nullable=True,
        doc="UUID linking this run to logs / downstream artifacts. U7+.",
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('running','success','failure')",
            name="backtest_runs_status_valid",
        ),
        CheckConstraint(
            "hit_rate IS NULL OR (hit_rate >= 0.0 AND hit_rate <= 1.0)",
            name="backtest_runs_hit_rate_range",
        ),
        CheckConstraint(
            "total_events >= 0",
            name="backtest_runs_total_events_non_negative",
        ),
        CheckConstraint(
            "hits >= 0 AND hits <= total_events",
            name="backtest_runs_hits_bounded",
        ),
    )


class EventPrediction(Base):
    """One prediction row inside a backtest run (per-event predictions)."""

    __tablename__ = "event_predictions"

    id: Mapped[int] = mapped_column(_BigIntPK, primary_key=True, autoincrement=True)
    backtest_run_id: Mapped[int] = mapped_column(
        _BigIntPK,
        ForeignKey("backtest_runs.id", name="fk_event_predictions_run_id"),
        nullable=False,
        index=True,
    )
    event_id: Mapped[int | None] = mapped_column(
        _BigIntPK,
        ForeignKey("event_calendar.id", name="fk_event_predictions_event_id"),
        nullable=True,
    )
    commodity: Mapped[Commodity] = mapped_column(
        _portable_enum(Commodity, "commodity_enum"),
        nullable=False,
    )
    predicted_direction: Mapped[str | None] = mapped_column(String(30), nullable=True)
    actual_direction: Mapped[str | None] = mapped_column(String(30), nullable=True)
    hit: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    latency_ms: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)


class AlertSent(Base):
    """Dedup ledger for alerts emitted by :func:`alerting.service.run_alert_cycle`.

    Every emitted :class:`alerting.schemas.Alert` writes one row.  Rules
    dedupe by ``(deduplication_key, sent_at within N hours)`` — see
    ``Config.alert_dedup_window_hours``.
    """

    __tablename__ = "alerts_sent"

    id: Mapped[int] = mapped_column(_BigIntPK, primary_key=True, autoincrement=True)
    alert_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
        doc="Unique alert id (UUID) generated by the emitting rule.",
    )
    rule_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    deduplication_key: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
    )
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        index=True,
    )
    channels_delivered: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        doc="List of channel class names that accepted the alert.",
    )
    context: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
        doc="Rule-specific context blob (serialisable).",
    )
    title: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
        default="",
        doc="Denormalised copy of Alert.title for quick dashboard rendering.",
    )
    body: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
        doc="Denormalised copy of Alert.body for quick dashboard rendering.",
    )

    __table_args__ = (
        CheckConstraint(
            "severity IN ('info','warning','error','critical')",
            name="alerts_sent_severity_valid",
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<AlertSent id={self.id} rule={self.rule_name} "
            f"severity={self.severity} dedup={self.deduplication_key!r}>"
        )


# ---------------------------------------------------------------------------
# backtest_results — U7 per-event detail table
#
# This is DISTINCT from ``event_predictions`` above.  ``event_predictions``
# ties predictions to entries in ``event_calendar`` (Sprint 3+ signal cal).
# ``backtest_results`` ties predictions to hand-compiled shock events
# defined in :mod:`backtest.scenarios` and carries the extra fields the
# U7 harness needs (predicted_magnitude, confidence, staleness).
# ---------------------------------------------------------------------------


class BacktestResultRow(Base):
    """Per-event scored outcome inside a :class:`BacktestRun`.

    Named ``BacktestResultRow`` (not ``BacktestResult``) to avoid shadowing
    the Pydantic sibling :class:`backtest.schemas.BacktestResult`.  The
    Pydantic type is the on-the-wire contract; this ORM class is only used
    at persist time.
    """

    __tablename__ = "backtest_results"

    id: Mapped[int] = mapped_column(_BigIntPK, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        _BigIntPK,
        ForeignKey("backtest_runs.id", name="fk_backtest_results_run_id"),
        nullable=False,
        index=True,
        doc="FK back to the parent backtest_runs row.",
    )
    event_id: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        doc="Stable event id (e.g. 'E1'); references backtest/scenarios.py.",
    )
    predicted_direction: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        doc="Direction emitted (up|down|stable|insufficient_signal).",
    )
    predicted_magnitude: Mapped[str | None] = mapped_column(
        String(16),
        nullable=True,
        doc="Magnitude band emitted; NULL if none.",
    )
    actual_direction: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        doc="Actual realised direction for the event.",
    )
    hit: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        doc="True iff predicted_direction == actual_direction.",
    )
    confidence: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        doc="Confidence bucket emitted (low|medium|high).",
    )
    staleness: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        doc="True if the forecast tripped the staleness flag.",
    )
    latency_days: Mapped[float | None] = mapped_column(
        Numeric(6, 2),
        nullable=True,
        doc="Days between the frozen-clock forecast call and event_date.",
    )

    def __repr__(self) -> str:  # pragma: no cover - trivial
        return (
            f"<BacktestResultRow id={self.id} run_id={self.run_id} "
            f"event={self.event_id!r} predicted={self.predicted_direction!r} "
            f"hit={self.hit}>"
        )
