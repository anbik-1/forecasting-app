"""0002 — articles table (Kathmandu Post RSS + future Tier-2 feeds).

Adds the ``articles`` table that stores raw news / RSS entries pending
LLM extraction (Unit 4 input).  See ``shared/models.py::Article`` for
column-level documentation.

Uses the same portable-BigInt-PK trick as 0001 (BigInteger on Postgres,
Integer on SQLite so the ROWID alias auto-increments).

Revision ID: 0002
Revises: 0001
Create Date: 2026-07-04
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# ---------------------------------------------------------------------------
# Alembic identifiers
# ---------------------------------------------------------------------------
revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Portable BigInteger primary key — same rationale as 0001_initial.py.
_BIG_INT_PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "articles",
        sa.Column("id", _BIG_INT_PK, primary_key=True, autoincrement=True),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("published_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "matched_keywords",
            sa.JSON(),
            nullable=False,
            # SQLite JSON default is a string literal; SA renders it correctly.
            server_default=sa.text("'[]'"),
        ),
        sa.Column(
            "extracted",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("text_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("source_url", name="uq_articles_source_url"),
        sa.UniqueConstraint("text_hash", name="uq_articles_text_hash"),
    )
    op.create_index(
        "ix_articles_extracted",
        "articles",
        ["extracted"],
    )
    op.create_index(
        "ix_articles_published_date",
        "articles",
        ["published_date"],
    )


def downgrade() -> None:
    op.drop_index("ix_articles_published_date", table_name="articles")
    op.drop_index("ix_articles_extracted", table_name="articles")
    op.drop_table("articles")
