"""Conflicts HTTP routes.

* ``GET /conflicts`` — list unresolved conflicts (filterable).
* ``POST /conflicts/{id}/resolve`` — mark a conflict resolved with an
  operator note + optional recategorisation.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from shared.config import Config
from shared.models import Conflict


class ResolveBody(BaseModel):
    resolution_note: str = Field(..., min_length=1, max_length=4000)
    resolved_by: str | None = Field(default=None, max_length=50)
    recategorize_as: str | None = Field(default=None, max_length=50)


def _serialise_conflict(cf: Conflict) -> dict[str, Any]:
    return {
        "id": cf.id,
        "commodity": cf.commodity.value,
        "grade": cf.grade.value,
        "fact_ids": list(cf.fact_ids or []),
        "timeframe_start": cf.timeframe_start.isoformat(),
        "timeframe_end": cf.timeframe_end.isoformat(),
        "description": cf.description,
        "reasoning": cf.reasoning,
        "categorized_as": cf.categorized_as,
        "resolved": bool(cf.resolved),
        "resolved_at": cf.resolved_at.isoformat() if cf.resolved_at else None,
        "resolved_by": cf.resolved_by,
        "resolution_note": cf.resolution_note,
        "created_at": cf.created_at.isoformat() if cf.created_at else None,
    }


def build_router(session_dep, config: Config) -> APIRouter:  # noqa: ANN001
    del config

    router = APIRouter(prefix="/conflicts", tags=["conflicts"])

    @router.get("")
    def list_conflicts(
        commodity: str | None = Query(default=None),
        category: str | None = Query(default=None),
        resolved: bool | None = Query(default=False),
        limit: int = Query(default=100, ge=1, le=1000),
        session: Session = Depends(session_dep),
    ) -> list[dict[str, Any]]:
        stmt = select(Conflict)
        if commodity:
            stmt = stmt.where(Conflict.commodity == commodity)
        if category:
            stmt = stmt.where(Conflict.categorized_as == category)
        if resolved is not None:
            stmt = stmt.where(Conflict.resolved.is_(bool(resolved)))
        stmt = stmt.order_by(Conflict.created_at.desc()).limit(limit)
        rows = session.execute(stmt).scalars().all()
        return [_serialise_conflict(cf) for cf in rows]

    @router.post("/{conflict_id}/resolve")
    def resolve_conflict(
        conflict_id: int,
        body: ResolveBody,
        session: Session = Depends(session_dep),
    ) -> dict[str, Any]:
        cf = session.get(Conflict, conflict_id)
        if cf is None:
            raise HTTPException(status_code=404, detail=f"conflict {conflict_id} not found")
        cf.resolved = True
        cf.resolved_at = datetime.now(UTC)
        cf.resolution_note = body.resolution_note
        cf.resolved_by = body.resolved_by or "operator"
        if body.recategorize_as:
            cf.categorized_as = body.recategorize_as
        session.flush()
        return _serialise_conflict(cf)

    return router


__all__ = ["build_router", "ResolveBody"]
