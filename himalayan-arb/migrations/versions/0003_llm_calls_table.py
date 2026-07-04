"""0003 — llm_calls audit table (U4 Extraction + U6 Layer B).

Creates the ``llm_calls`` table used by :class:`shared.llm_client.LLMClient`
implementations (real Anthropic + mock) to log every completion attempt.
Column shape mirrors :class:`shared.models.LLMCall` exactly.

Chain: 0004_conflicts_table → 0003_llm_calls.  ``down_revision`` points at
``0004`` intentionally: the pre-existing migration tree has multiple branches
at revision 0002, and this migration extends the current tip so
``alembic upgrade head`` remains monotonic.

Revision ID: 0003
Revises: 0004
Create Date: 2026-07-04
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# ---------------------------------------------------------------------------
# Alembic identifiers
# ---------------------------------------------------------------------------
revision: str = "0003"
down_revision: Union[str, Sequence[str], None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Portable BigInteger PK (SQLite falls back to Integer for ROWID
# auto-increment; see rationale in shared/models.py).
_BIG_INT_PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "llm_calls",
        sa.Column("id", _BIG_INT_PK, primary_key=True, autoincrement=True),
        sa.Column("called_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("prompt_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "prompt_tokens",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "completion_tokens",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "cost_usd",
            sa.Numeric(12, 6),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "latency_ms",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "success",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("purpose", sa.String(length=100), nullable=True),
        sa.Column("correlation_id", sa.String(length=36), nullable=True),
        sa.CheckConstraint(
            "prompt_tokens >= 0",
            name="ck_llm_calls_prompt_tokens_non_negative",
        ),
        sa.CheckConstraint(
            "completion_tokens >= 0",
            name="ck_llm_calls_completion_tokens_non_negative",
        ),
        sa.CheckConstraint(
            "cost_usd >= 0",
            name="ck_llm_calls_cost_usd_non_negative",
        ),
        sa.CheckConstraint(
            "latency_ms >= 0",
            name="ck_llm_calls_latency_ms_non_negative",
        ),
    )
    op.create_index(
        "ix_llm_calls_called_at",
        "llm_calls",
        ["called_at"],
    )
    op.create_index(
        "ix_llm_calls_prompt_hash",
        "llm_calls",
        ["prompt_hash"],
    )
    op.create_index(
        "ix_llm_calls_correlation_id",
        "llm_calls",
        ["correlation_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_llm_calls_correlation_id", table_name="llm_calls")
    op.drop_index("ix_llm_calls_prompt_hash", table_name="llm_calls")
    op.drop_index("ix_llm_calls_called_at", table_name="llm_calls")
    op.drop_table("llm_calls")
