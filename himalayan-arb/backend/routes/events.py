"""Events HTTP routes.

* ``GET /events`` — list events (filterable by status/type).
* ``POST /events`` — create a new event (defaults to status='draft').
* ``POST /events/{id}/approve`` — promote a draft to active.
* ``POST /events/{id}/expire`` — mark an event expired (soft-delete).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from shared.config import Config
from shared.models import EventCalendar, EventStatus, EventType


class CreateEventBody(BaseModel):
    event_type: str = Field(..., description="One of EventType.value strings.")
    name: str = Field(..., min_length=1, max_length=200)
    description: str = Field(..., min_length=1)
    active_start: date
    active_end: date
    commodity_scope: list[str] = Field(default_factory=list)
    region_scope: str | None = Field(default=None, max_length=200)
    recurrence: str = Field(default="once")
    source_reference: str | None = Field(default=None, max_length=500)
    created_by: str | None = Field(default=None, max_length=50)


class UpdateEventBody(BaseModel):
    """PUT /events/{id} payload — every field optional (U5 §6)."""

    event_type: str | None = Field(default=None)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, min_length=1)
    active_start: date | None = None
    active_end: date | None = None
    commodity_scope: list[str] | None = None
    region_scope: str | None = Field(default=None, max_length=200)
    recurrence: str | None = None
    source_reference: str | None = Field(default=None, max_length=500)


class UpdateEventBody(BaseModel):
    """Partial-update body for ``PUT /events/{id}``.

    Every field is optional; only the fields present in the request body
    are applied to the event row.  Missing fields leave the existing value
    untouched.
    """

    event_type: str | None = Field(default=None)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, min_length=1)
    active_start: date | None = None
    active_end: date | None = None
    commodity_scope: list[str] | None = None
    region_scope: str | None = Field(default=None, max_length=200)
    recurrence: str | None = None
    source_reference: str | None = Field(default=None, max_length=500)
    status: str | None = None


def _serialise_event(ev: EventCalendar) -> dict[str, Any]:
    return {
        "id": ev.id,
        "event_type": ev.event_type.value if hasattr(ev.event_type, "value") else str(ev.event_type),
        "commodity_scope": list(ev.commodity_scope or []),
        "region_scope": ev.region_scope,
        "name": ev.name,
        "description": ev.description,
        "active_start": ev.active_start.isoformat(),
        "active_end": ev.active_end.isoformat(),
        "recurrence": ev.recurrence,
        "status": ev.status.value if hasattr(ev.status, "value") else str(ev.status),
        "source_reference": ev.source_reference,
        "created_by": ev.created_by,
    }


def build_router(session_dep, config: Config) -> APIRouter:  # noqa: ANN001
    del config

    router = APIRouter(prefix="/events", tags=["events"])

    @router.get("")
    def list_events(
        status: str | None = Query(default=None),
        event_type: str | None = Query(default=None),
        session: Session = Depends(session_dep),
        limit: int = Query(default=200, ge=1, le=1000),
    ) -> list[dict[str, Any]]:
        stmt = select(EventCalendar)
        if status:
            stmt = stmt.where(EventCalendar.status == status)
        if event_type:
            stmt = stmt.where(EventCalendar.event_type == event_type)
        stmt = stmt.order_by(EventCalendar.active_start.desc()).limit(limit)
        rows = session.execute(stmt).scalars().all()
        return [_serialise_event(ev) for ev in rows]

    @router.post("")
    def create_event(
        body: CreateEventBody,
        session: Session = Depends(session_dep),
    ) -> dict[str, Any]:
        if body.active_end < body.active_start:
            raise HTTPException(status_code=400, detail="active_end must be >= active_start")
        try:
            evt_type = EventType(body.event_type)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"invalid event_type: {exc}") from exc

        ev = EventCalendar(
            event_type=evt_type,
            commodity_scope=list(body.commodity_scope),
            region_scope=body.region_scope,
            name=body.name,
            description=body.description,
            active_start=body.active_start,
            active_end=body.active_end,
            recurrence=body.recurrence,
            status=EventStatus.DRAFT,
            source_reference=body.source_reference,
            created_by=body.created_by or "operator",
        )
        session.add(ev)
        session.flush()
        return _serialise_event(ev)

    @router.post("/{event_id}/approve")
    def approve_event(
        event_id: int,
        session: Session = Depends(session_dep),
    ) -> dict[str, Any]:
        ev = session.get(EventCalendar, event_id)
        if ev is None:
            raise HTTPException(status_code=404, detail=f"event {event_id} not found")
        ev.status = EventStatus.ACTIVE
        ev.updated_at = datetime.now(UTC)
        session.flush()
        return _serialise_event(ev)

    @router.post("/{event_id}/expire")
    def expire_event(
        event_id: int,
        session: Session = Depends(session_dep),
    ) -> dict[str, Any]:
        ev = session.get(EventCalendar, event_id)
        if ev is None:
            raise HTTPException(status_code=404, detail=f"event {event_id} not found")
        ev.status = EventStatus.EXPIRED
        ev.updated_at = datetime.now(UTC)
        session.flush()
        return _serialise_event(ev)

    # ------------------------------------------------------------------
    # U5 §6 additions — PUT /events/{id} and DELETE /events/{id}
    # (soft-delete via status='expired').
    # ------------------------------------------------------------------

    @router.put("/{event_id}")
    def update_event(
        event_id: int,
        body: UpdateEventBody,
        session: Session = Depends(session_dep),
    ) -> dict[str, Any]:
        """Update mutable fields on an existing event.

        ``status`` is intentionally NOT editable here — use the
        approve / expire / delete endpoints instead.
        """
        ev = session.get(EventCalendar, event_id)
        if ev is None:
            raise HTTPException(
                status_code=404, detail=f"event {event_id} not found"
            )
        updates = body.model_dump(exclude_unset=True)
        if "event_type" in updates:
            try:
                ev.event_type = EventType(updates["event_type"])
            except ValueError as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"invalid event_type: {exc}",
                ) from exc
        if "commodity_scope" in updates:
            ev.commodity_scope = list(updates["commodity_scope"])
        for field in ("name", "description", "region_scope", "recurrence", "source_reference"):
            if field in updates:
                setattr(ev, field, updates[field])
        if "active_start" in updates:
            ev.active_start = updates["active_start"]
        if "active_end" in updates:
            ev.active_end = updates["active_end"]
        if ev.active_end < ev.active_start:
            raise HTTPException(
                status_code=400,
                detail="active_end must be >= active_start",
            )
        ev.updated_at = datetime.now(UTC)
        session.flush()
        return _serialise_event(ev)

    @router.delete("/{event_id}")
    def delete_event(
        event_id: int,
        session: Session = Depends(session_dep),
    ) -> dict[str, Any]:
        """Soft-delete an event by transitioning it to ``status='expired'``."""
        ev = session.get(EventCalendar, event_id)
        if ev is None:
            raise HTTPException(
                status_code=404, detail=f"event {event_id} not found"
            )
        if ev.status is not EventStatus.EXPIRED:
            ev.status = EventStatus.EXPIRED
            ev.updated_at = datetime.now(UTC)
            session.flush()
        return _serialise_event(ev)

    return router


__all__ = ["build_router", "CreateEventBody", "UpdateEventBody"]
