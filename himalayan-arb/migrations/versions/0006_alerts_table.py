"""0006 — alerts_sent table (U9 Alerting)

Creates :class:`shared.models.AlertSent`, the dedup ledger written by
:func:`alerting.service.run_alert_cycle` after every dispatched alert.

Every column is portable across SQLite (MVP-Zero local) and Postgres 16
(production) — VARCHAR + CHECK for severity, JSON columns for
``channels_delivered`` / ``context`` (SQLite serialises to TEXT, Postgres
uses native JSON).

Revision ID: 0006
Revises: 0005
Create Date: 2026-07-04
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# ---------------------------------------------------------------------------
# Alembic identifiers
# ---------------------------------------------------------------------------
revision: str = "0006"
down_revision: Union[str, Sequence[str], None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Portable BigInteger primary key (see 0001_initial for rationale).
_BIG_INT_PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")

_SEVERITY_VALUES = ("info", "warning", "error", "critical")


def upgrade() -> None:
    """Create the ``alerts_sent`` table + supporting indexes."""
    op.create_table(
        "alerts_sent",
        sa.Column("id", _BIG_INT_PK, primary_key=True, autoincrement=True),
        sa.Column("alert_id", sa.String(length=64), nullable=False),
        sa.Column("rule_name", sa.String(length=100), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("deduplication_key", sa.String(length=255), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("channels_delivered", sa.JSON(), nullable=False),
        sa.Column("context", sa.JSON(), nullable=False),
        sa.Column(
            "title",
            sa.String(length=500),
            nullable=False,
            server_default="",
        ),
        sa.Column(
            "body",
            sa.Text(),
            nullable=False,
            server_default="",
        ),
        sa.UniqueConstraint("alert_id", name="uq_alerts_sent_alert_id"),
        sa.CheckConstraint(
            "severity IN ('info','warning','error','critical')",
            name="ck_alerts_sent_severity_valid",
        ),
    )
    op.create_index(
        "ix_alerts_sent_rule_name",
        "alerts_sent",
        ["rule_name"],
    )
    op.create_index(
        "ix_alerts_sent_deduplication_key",
        "alerts_sent",
        ["deduplication_key"],
    )
    op.create_index(
        "ix_alerts_sent_sent_at",
        "alerts_sent",
        ["sent_at"],
    )
    # Silence lint: _SEVERITY_VALUES is documentary; the enum-like list is
    # inlined into the CheckConstraint above so upgrades don't require
    # rewriting the check with a rename.
    _ = _SEVERITY_VALUES


def downgrade() -> None:
    """Drop the ``alerts_sent`` table and its indexes."""
    op.drop_index("ix_alerts_sent_sent_at", table_name="alerts_sent")
    op.drop_index(
        "ix_alerts_sent_deduplication_key",
        table_name="alerts_sent",
    )
    op.drop_index("ix_alerts_sent_rule_name", table_name="alerts_sent")
    op.drop_table("alerts_sent")
