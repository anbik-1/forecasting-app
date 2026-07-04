"""0004 — conflicts table (reconciliation ledger)

Adds :class:`shared.models.Conflict` — the append-only ledger of
divergent-price-fact events emitted by the reconciliation agent.

Depends on revision 0002 (event_calendar); revision 0003 is
intentionally reserved for a parallel workstream and does not exist
in this branch — the chain is 0001 → 0002 → 0004.

Revision ID: 0004
Revises: 0002
Create Date: 2026-07-04
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# ---------------------------------------------------------------------------
# Alembic identifiers
# ---------------------------------------------------------------------------
revision: str = "0004"
down_revision: Union[str, Sequence[str], None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_BIG_INT_PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")

_COMMODITY_VALUES = ("large_cardamom", "ginger", "broom_grass")
_GRADE_VALUES = (
    "bold",
    "jumbo_jet",
    "ordinary",
    "badadana",
    "chotadana",
    "fresh",
    "dried",
    "unspecified",
)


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
        "conflicts",
        sa.Column("id", _BIG_INT_PK, primary_key=True, autoincrement=True),
        sa.Column("fact_ids", sa.JSON(), nullable=False),
        _enum_column("commodity", _COMMODITY_VALUES, nullable=False),
        _enum_column("grade", _GRADE_VALUES, nullable=False),
        sa.Column("timeframe_start", sa.Date(), nullable=False),
        sa.Column("timeframe_end", sa.Date(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("reasoning", sa.Text(), nullable=False),
        sa.Column(
            "categorized_as",
            sa.String(length=50),
            nullable=False,
            server_default="unknown",
        ),
        sa.Column(
            "resolved",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_by", sa.String(length=50), nullable=True),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "timeframe_end >= timeframe_start",
            name="ck_conflicts_timeframe_ordered",
        ),
    )
    op.create_index("ix_conflicts_commodity", "conflicts", ["commodity"])
    op.create_index("ix_conflicts_grade", "conflicts", ["grade"])
    op.create_index("ix_conflicts_categorized_as", "conflicts", ["categorized_as"])
    op.create_index("ix_conflicts_resolved", "conflicts", ["resolved"])
    op.create_index("ix_conflicts_created_at", "conflicts", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_conflicts_created_at", table_name="conflicts")
    op.drop_index("ix_conflicts_resolved", table_name="conflicts")
    op.drop_index("ix_conflicts_categorized_as", table_name="conflicts")
    op.drop_index("ix_conflicts_grade", table_name="conflicts")
    op.drop_index("ix_conflicts_commodity", table_name="conflicts")
    op.drop_table("conflicts")
