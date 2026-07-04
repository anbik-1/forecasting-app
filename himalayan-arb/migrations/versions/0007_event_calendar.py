"""0007 — event_calendar table

Adds :class:`shared.models.EventCalendar` to the schema.  The table stores
recurring calendar events (harvests, festivals, wedding seasons, Ramadan)
and one-off historical shock events used by the reconciliation agent, the
forecast engine, and the backtest agent.

Every enum column (``event_type``, ``status``) is stored as VARCHAR + CHECK
constraint so the DDL is identical on SQLite (MVP-Zero local) and Postgres
16 (production).  Recurrence is a plain ``String(20)`` with a check
constraint so operators can propose new patterns without a migration.

Revision ID: 0007_ec
Revises: 0006
Create Date: 2026-07-04
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# ---------------------------------------------------------------------------
# Alembic identifiers
# ---------------------------------------------------------------------------
revision: str = "0007_ec"
down_revision: Union[str, Sequence[str], None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Portable BigInteger primary key (see 0001_initial for rationale).
_BIG_INT_PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")

# Enum values — must stay in sync with shared/models.py.
_EVENT_TYPE_VALUES = (
    "harvest_start",
    "harvest_end",
    "festival_demand",
    "wedding_season",
    "quarantine_event",
    "dgft_notice",
    "weather_anomaly",
    "border_closure",
    "other",
)
_EVENT_STATUS_VALUES = ("draft", "active", "expired")
_RECURRENCE_VALUES = ("once", "yearly", "yearly_lunar_hijri")


def _enum_column(
    name: str,
    values: tuple[str, ...],
    *,
    nullable: bool = False,
    server_default: str | None = None,
) -> sa.Column:
    """Portable VARCHAR + CHECK enum column definition."""
    return sa.Column(
        name,
        sa.Enum(
            *values,
            name=f"{name}_enum",
            native_enum=False,
            create_constraint=True,
            length=32,
        ),
        nullable=nullable,
        server_default=server_default,
    )


def upgrade() -> None:
    op.create_table(
        "event_calendar",
        sa.Column("id", _BIG_INT_PK, primary_key=True, autoincrement=True),
        _enum_column("event_type", _EVENT_TYPE_VALUES, nullable=False),
        sa.Column("commodity_scope", sa.JSON(), nullable=False),
        sa.Column("region_scope", sa.String(length=200), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("active_start", sa.Date(), nullable=False),
        sa.Column("active_end", sa.Date(), nullable=False),
        sa.Column(
            "recurrence",
            sa.String(length=20),
            nullable=False,
            server_default="once",
        ),
        _enum_column(
            "status",
            _EVENT_STATUS_VALUES,
            nullable=False,
            server_default="draft",
        ),
        sa.Column("source_reference", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_by",
            sa.String(length=50),
            nullable=False,
            server_default="system",
        ),
        sa.CheckConstraint(
            "recurrence IN " + str(_RECURRENCE_VALUES),
            name="ck_event_calendar_recurrence_valid",
        ),
        sa.CheckConstraint(
            "active_end >= active_start",
            name="ck_event_calendar_active_window_ordered",
        ),
    )
    op.create_index(
        "ix_event_calendar_event_type",
        "event_calendar",
        ["event_type"],
    )
    op.create_index(
        "ix_event_calendar_active_start",
        "event_calendar",
        ["active_start"],
    )
    op.create_index(
        "ix_event_calendar_status",
        "event_calendar",
        ["status"],
    )
    op.create_index(
        "ix_event_calendar_status_active_start",
        "event_calendar",
        ["status", "active_start"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_event_calendar_status_active_start",
        table_name="event_calendar",
    )
    op.drop_index("ix_event_calendar_status", table_name="event_calendar")
    op.drop_index("ix_event_calendar_active_start", table_name="event_calendar")
    op.drop_index("ix_event_calendar_event_type", table_name="event_calendar")
    op.drop_table("event_calendar")
