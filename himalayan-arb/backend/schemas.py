"""Pydantic response / request schemas for the FastAPI backend.

Per the U5 spec we do not maintain separate response DTOs — routes read
and return ORM objects directly, wrapped with a ``from_attributes=True``
Pydantic model so FastAPI's serializer can traverse them safely.

Only the fields we need on the wire are declared here; extra ORM
attributes are ignored (Pydantic v2 default).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# EventCalendar
# ---------------------------------------------------------------------------


class EventCalendarRead(BaseModel):
    """Wire representation of an :class:`shared.models.EventCalendar` row."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    event_type: Any  # SQLAlchemy Enum → serialised as its string value
    commodity_scope: list[str]
    region_scope: str | None = None
    name: str
    description: str
    active_start: date
    active_end: date
    recurrence: str
    status: Any
    source_reference: str | None = None
    created_at: datetime
    updated_at: datetime
    created_by: str


class EventCalendarCreate(BaseModel):
    """Payload accepted by ``POST /events``.

    ``status`` is intentionally not accepted; new rows always land as
    ``draft`` and must be explicitly approved via
    ``POST /events/{id}/approve`` per FR-EC-3 / FR-EC-4.
    """

    model_config = ConfigDict(extra="forbid")

    event_type: str
    commodity_scope: list[str] = Field(default_factory=list)
    region_scope: str | None = None
    name: str = Field(..., min_length=1, max_length=200)
    description: str = Field(..., min_length=1)
    active_start: date
    active_end: date
    recurrence: str = "once"
    source_reference: str | None = None
    created_by: str = "operator"


class EventCalendarUpdate(BaseModel):
    """Payload accepted by ``PUT /events/{id}`` — every field optional."""

    model_config = ConfigDict(extra="forbid")

    event_type: str | None = None
    commodity_scope: list[str] | None = None
    region_scope: str | None = None
    name: str | None = None
    description: str | None = None
    active_start: date | None = None
    active_end: date | None = None
    recurrence: str | None = None
    source_reference: str | None = None


# ---------------------------------------------------------------------------
# Conflict
# ---------------------------------------------------------------------------


class ConflictRead(BaseModel):
    """Wire representation of a :class:`shared.models.Conflict` row."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    fact_ids: list[int]
    commodity: Any
    grade: Any
    timeframe_start: date
    timeframe_end: date
    description: str
    reasoning: str
    categorized_as: str
    resolved: bool
    resolved_at: datetime | None = None
    resolved_by: str | None = None
    resolution_note: str | None = None
    created_at: datetime


class ConflictResolvePayload(BaseModel):
    """Payload accepted by ``POST /conflicts/{id}/resolve``."""

    model_config = ConfigDict(extra="forbid")

    resolved_by: str = Field(..., min_length=1, max_length=50)
    resolution_note: str | None = None


__all__ = [
    "EventCalendarRead",
    "EventCalendarCreate",
    "EventCalendarUpdate",
    "ConflictRead",
    "ConflictResolvePayload",
]
