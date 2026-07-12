"""Pydantic schemas for the reconciliation agent.

The reconciliation agent writes ORM :class:`shared.models.Conflict` rows to
the database; the run itself returns a structured summary via
:class:`ReconciliationRunSummary` so callers (CLI, FastAPI endpoints, tests)
can log run outcomes without re-querying the DB.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ReconciliationRunSummary(BaseModel):
    """Result of a single :class:`ReconciliationAgent.run` invocation.

    ``conflicts_found`` counts every distinct (commodity, grade)
    conflict detected in this run — including ones that already
    existed and were merely updated.  ``conflicts_new`` is the
    subset that was newly inserted (i.e. did not exist before).
    """

    model_config = ConfigDict(frozen=True)

    started_at: datetime = Field(
        ...,
        description="UTC, tz-aware timestamp when the run started.",
    )
    finished_at: datetime = Field(
        ...,
        description="UTC, tz-aware timestamp when the run completed.",
    )
    conflicts_found: int = Field(
        ...,
        ge=0,
        description="Total number of conflicts detected in this run "
        "(new + already-existing).",
    )
    conflicts_new: int = Field(
        ...,
        ge=0,
        description="Number of conflict rows newly inserted this run "
        "(excludes idempotent updates).",
    )
    correlation_id: str = Field(
        ...,
        min_length=1,
        description="UUID linking this run to log lines and downstream "
        "artifacts.",
    )


__all__ = ["ReconciliationRunSummary"]
