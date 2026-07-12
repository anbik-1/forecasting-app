"""0005 — U7 backtest tables

Adds the columns/tables needed by the U7 Backtest Harness:

1. Extends ``backtest_runs`` with the fields the U7 harness populates
   (``scenario_id``, ``model_version``, ``layer_b_enabled``,
   ``total_events``, ``hits``, ``false_positives``, ``avg_latency_days``,
   ``report_json``, ``correlation_id``).  All are nullable / defaulted so
   pre-U7 rows keep working.

2. Creates a new ``backtest_results`` table.  This is deliberately
   distinct from ``event_predictions`` (which ties to
   ``event_calendar`` for the online signal calendar); ``backtest_results``
   binds to the hand-compiled shock events in :mod:`backtest.scenarios`.

This migration is hand-written for determinism across SQLAlchemy patch
versions and across SQLite / Postgres.  Uses ``op.batch_alter_table`` so
SQLite ALTER TABLE limitations are handled transparently.

Revision ID: 0005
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
revision: str = "0005"
# NOTE: 0002-0004 are reserved slots not yet used in this repo.  Once those
# migrations land, the ``down_revision`` chain will be repaired to point at
# whatever migration immediately precedes U7 in the tree.
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Portable BigInteger primary key.  See migrations/versions/0001_initial.py
# for the rationale.
_BIG_INT_PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    # --- Ensure backtest_runs exists.  Prior migrations may or may not have
    # created it depending on the deployment history; in this repo the table
    # is not created by 0001 so we own creation here.  We create with the
    # union of pre-U7 columns (from shared/models.py) and U7 additions.
    inspector = sa.inspect(op.get_bind())
    existing_tables = set(inspector.get_table_names())

    if "backtest_runs" not in existing_tables:
        op.create_table(
            "backtest_runs",
            sa.Column("id", _BIG_INT_PK, primary_key=True, autoincrement=True),
            sa.Column(
                "started_at", sa.DateTime(timezone=True), nullable=False
            ),
            sa.Column(
                "finished_at", sa.DateTime(timezone=True), nullable=True
            ),
            sa.Column(
                "status",
                sa.String(length=20),
                nullable=False,
                server_default="running",
            ),
            sa.Column("hit_rate", sa.Numeric(6, 4), nullable=True),
            sa.Column("false_positive_rate", sa.Numeric(6, 4), nullable=True),
            sa.Column("avg_latency_ms", sa.Numeric(10, 2), nullable=True),
            sa.Column(
                "predictions_total",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
            sa.Column("notes", sa.Text(), nullable=True),
            # U7 additions
            sa.Column("scenario_id", sa.String(length=50), nullable=True),
            sa.Column("model_version", sa.String(length=50), nullable=True),
            sa.Column(
                "layer_b_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
            sa.Column(
                "total_events",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
            sa.Column(
                "hits",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
            sa.Column(
                "false_positives",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
            sa.Column("avg_latency_days", sa.Numeric(5, 2), nullable=True),
            sa.Column("report_json", sa.JSON(), nullable=True),
            sa.Column("correlation_id", sa.String(length=36), nullable=True),
            sa.CheckConstraint(
                "status IN ('running','success','failure')",
                name="backtest_runs_status_valid",
            ),
            sa.CheckConstraint(
                "hit_rate IS NULL OR (hit_rate >= 0.0 AND hit_rate <= 1.0)",
                name="backtest_runs_hit_rate_range",
            ),
            sa.CheckConstraint(
                "total_events >= 0",
                name="backtest_runs_total_events_non_negative",
            ),
            sa.CheckConstraint(
                "hits >= 0 AND hits <= total_events",
                name="backtest_runs_hits_bounded",
            ),
        )
        op.create_index(
            "ix_backtest_runs_scenario_id",
            "backtest_runs",
            ["scenario_id"],
        )
        op.create_index(
            "ix_backtest_runs_started_at",
            "backtest_runs",
            ["started_at"],
        )
    else:
        # Table exists — add the U7 columns via batch_alter_table so SQLite
        # is happy.
        existing_cols = {
            c["name"] for c in inspector.get_columns("backtest_runs")
        }
        u7_cols: list[tuple[str, sa.Column]] = [
            ("scenario_id", sa.Column("scenario_id", sa.String(length=50), nullable=True)),
            ("model_version", sa.Column("model_version", sa.String(length=50), nullable=True)),
            (
                "layer_b_enabled",
                sa.Column(
                    "layer_b_enabled",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                ),
            ),
            (
                "total_events",
                sa.Column(
                    "total_events",
                    sa.Integer(),
                    nullable=False,
                    server_default="0",
                ),
            ),
            (
                "hits",
                sa.Column(
                    "hits",
                    sa.Integer(),
                    nullable=False,
                    server_default="0",
                ),
            ),
            (
                "false_positives",
                sa.Column(
                    "false_positives",
                    sa.Integer(),
                    nullable=False,
                    server_default="0",
                ),
            ),
            ("avg_latency_days", sa.Column("avg_latency_days", sa.Numeric(5, 2), nullable=True)),
            ("report_json", sa.Column("report_json", sa.JSON(), nullable=True)),
            ("correlation_id", sa.Column("correlation_id", sa.String(length=36), nullable=True)),
        ]
        with op.batch_alter_table("backtest_runs") as batch_op:
            for name, col in u7_cols:
                if name not in existing_cols:
                    batch_op.add_column(col)

    # --- Create backtest_results detail table.
    if "backtest_results" not in existing_tables:
        op.create_table(
            "backtest_results",
            sa.Column("id", _BIG_INT_PK, primary_key=True, autoincrement=True),
            sa.Column("run_id", _BIG_INT_PK, nullable=False),
            sa.Column("event_id", sa.String(length=50), nullable=False),
            sa.Column("predicted_direction", sa.String(length=24), nullable=False),
            sa.Column("predicted_magnitude", sa.String(length=16), nullable=True),
            sa.Column("actual_direction", sa.String(length=24), nullable=False),
            sa.Column("hit", sa.Boolean(), nullable=False),
            sa.Column("confidence", sa.String(length=16), nullable=False),
            sa.Column(
                "staleness",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
            sa.Column("latency_days", sa.Numeric(6, 2), nullable=True),
            sa.ForeignKeyConstraint(
                ["run_id"],
                ["backtest_runs.id"],
                name="fk_backtest_results_run_id_backtest_runs",
            ),
        )
        op.create_index(
            "ix_backtest_results_run_id",
            "backtest_results",
            ["run_id"],
        )


def downgrade() -> None:
    # Drop backtest_results first (FK dependency).
    op.drop_index("ix_backtest_results_run_id", table_name="backtest_results")
    op.drop_table("backtest_results")

    # Drop U7 columns from backtest_runs (leave the pre-U7 table intact).
    with op.batch_alter_table("backtest_runs") as batch_op:
        for col in (
            "correlation_id",
            "report_json",
            "avg_latency_days",
            "false_positives",
            "hits",
            "total_events",
            "layer_b_enabled",
            "model_version",
            "scenario_id",
        ):
            batch_op.drop_column(col)
