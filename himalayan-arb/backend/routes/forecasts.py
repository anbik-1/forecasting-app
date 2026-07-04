"""Forecast HTTP routes.

Exposed endpoints (all under prefix ``/forecasts``):

* ``GET /forecasts`` — list forecasts, filterable by commodity / grade /
  horizon / only_actionable / limit.
* ``GET /forecasts/{id}`` — detail view with resolved evidence chain
  (list of :class:`~shared.models.PriceFact` rows joined by
  ``evidence_fact_ids``).
* ``POST /forecasts/{id}/review`` — mark a forecast as human-reviewed
  and stamp a reviewer note.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from shared.config import Config
from shared.models import Forecast, PriceFact


class ReviewBody(BaseModel):
    """Body payload for ``POST /forecasts/{id}/review``."""

    reviewer_note: str = Field(
        ...,
        min_length=1,
        max_length=4000,
        description="Free-form reviewer note recorded on the forecast row.",
    )


def _serialise_forecast(fc: Forecast) -> dict[str, Any]:
    return {
        "id": fc.id,
        "commodity": fc.commodity.value,
        "grade": fc.grade.value,
        "horizon": fc.horizon,
        "direction": fc.direction.value,
        "magnitude_band": fc.magnitude_band.value if fc.magnitude_band else None,
        "confidence": fc.confidence.value,
        "reasoning": fc.reasoning,
        "evidence_fact_ids": list(fc.evidence_fact_ids or []),
        "generated_at": fc.generated_at.isoformat() if fc.generated_at else None,
        "staleness_flag": bool(fc.staleness_flag),
        "human_reviewed": bool(fc.human_reviewed),
        "human_reviewer_note": fc.human_reviewer_note,
        "reviewed_at": fc.reviewed_at.isoformat() if fc.reviewed_at else None,
        "model_version": fc.model_version,
    }


def _serialise_fact(f: PriceFact) -> dict[str, Any]:
    return {
        "id": f.id,
        "commodity": f.commodity.value,
        "grade": f.grade.value,
        "value_numeric": float(f.value_numeric) if f.value_numeric is not None else None,
        "unit": f.unit,
        "location": f.location,
        "event_date": f.event_date.isoformat(),
        "fetch_datetime": f.fetch_datetime.isoformat(),
        "source_url": f.source_url,
        "source_tier": f.source_tier,
        "confidence": f.confidence.value,
        "extraction_note": f.extraction_note,
    }


def build_router(session_dep, config: Config) -> APIRouter:  # noqa: ANN001
    """Return an :class:`APIRouter` bound to ``session_dep``."""
    del config  # currently unused; kept for symmetry / future filters

    router = APIRouter(prefix="/forecasts", tags=["forecasts"])

    @router.get("")
    def list_forecasts(
        commodity: str | None = Query(default=None),
        grade: str | None = Query(default=None),
        horizon: str | None = Query(default=None),
        only_actionable: bool = Query(default=False),
        limit: int = Query(default=100, ge=1, le=1000),
        session: Session = Depends(session_dep),
    ) -> list[dict[str, Any]]:
        stmt = select(Forecast)
        if commodity:
            stmt = stmt.where(Forecast.commodity == commodity)
        if grade:
            stmt = stmt.where(Forecast.grade == grade)
        if horizon:
            stmt = stmt.where(Forecast.horizon == horizon)
        if only_actionable:
            # "Actionable" = high confidence + not stale + human_reviewed
            stmt = stmt.where(Forecast.confidence == "high")
            stmt = stmt.where(Forecast.staleness_flag.is_(False))
            stmt = stmt.where(Forecast.human_reviewed.is_(True))
        stmt = stmt.order_by(Forecast.generated_at.desc()).limit(limit)
        rows = session.execute(stmt).scalars().all()
        return [_serialise_forecast(fc) for fc in rows]

    @router.get("/{forecast_id}")
    def get_forecast(
        forecast_id: int,
        session: Session = Depends(session_dep),
    ) -> dict[str, Any]:
        fc = session.get(Forecast, forecast_id)
        if fc is None:
            raise HTTPException(status_code=404, detail=f"forecast {forecast_id} not found")

        payload = _serialise_forecast(fc)
        # Resolve evidence chain (PriceFact rows).
        evidence_ids = list(fc.evidence_fact_ids or [])
        if evidence_ids:
            fact_rows = session.execute(
                select(PriceFact).where(PriceFact.id.in_(evidence_ids))
            ).scalars().all()
            fact_by_id = {f.id: f for f in fact_rows}
            payload["evidence_chain"] = [
                _serialise_fact(fact_by_id[fid]) for fid in evidence_ids if fid in fact_by_id
            ]
        else:
            payload["evidence_chain"] = []
        return payload

    @router.post("/{forecast_id}/review")
    def review_forecast(
        forecast_id: int,
        body: ReviewBody,
        session: Session = Depends(session_dep),
    ) -> dict[str, Any]:
        fc = session.get(Forecast, forecast_id)
        if fc is None:
            raise HTTPException(status_code=404, detail=f"forecast {forecast_id} not found")

        fc.human_reviewed = True
        fc.human_reviewer_note = body.reviewer_note
        fc.reviewed_at = datetime.now(UTC)
        session.flush()
        return _serialise_forecast(fc)

    return router


__all__ = ["build_router", "ReviewBody"]
