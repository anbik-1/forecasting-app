"""Backtest HTTP routes.

* ``GET /backtest/runs`` — list recent backtest runs (with summary metrics).
* ``GET /backtest/runs/{id}`` — detail incl. per-event predictions.
* ``POST /backtest/run`` — enqueue a fresh backtest (returns run id).

The actual scoring logic lives in the U7 backtest package; this route
just registers a ``BacktestRun`` row and returns immediately.  A worker
(or the U7 CLI) picks it up.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from shared.config import Config
from shared.models import BacktestRun, EventPrediction


def _serialise_run(run: BacktestRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "status": run.status,
        "hit_rate": float(run.hit_rate) if run.hit_rate is not None else None,
        "false_positive_rate": (
            float(run.false_positive_rate) if run.false_positive_rate is not None else None
        ),
        "avg_latency_ms": float(run.avg_latency_ms) if run.avg_latency_ms is not None else None,
        "predictions_total": int(run.predictions_total or 0),
        "notes": run.notes,
    }


def _serialise_prediction(p: EventPrediction) -> dict[str, Any]:
    return {
        "id": p.id,
        "backtest_run_id": p.backtest_run_id,
        "event_id": p.event_id,
        "commodity": p.commodity.value,
        "predicted_direction": p.predicted_direction,
        "actual_direction": p.actual_direction,
        "hit": bool(p.hit),
        "latency_ms": float(p.latency_ms) if p.latency_ms is not None else None,
    }


def build_router(session_dep, config: Config) -> APIRouter:  # noqa: ANN001
    del config

    router = APIRouter(prefix="/backtest", tags=["backtest"])

    @router.get("/runs")
    def list_runs(
        session: Session = Depends(session_dep),
        limit: int = Query(default=25, ge=1, le=200),
    ) -> list[dict[str, Any]]:
        rows = session.execute(
            select(BacktestRun).order_by(BacktestRun.started_at.desc()).limit(limit)
        ).scalars().all()
        return [_serialise_run(r) for r in rows]

    @router.get("/runs/{run_id}")
    def get_run(
        run_id: int,
        session: Session = Depends(session_dep),
    ) -> dict[str, Any]:
        run = session.get(BacktestRun, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail=f"backtest run {run_id} not found")
        payload = _serialise_run(run)
        preds = session.execute(
            select(EventPrediction).where(EventPrediction.backtest_run_id == run_id)
        ).scalars().all()
        payload["predictions"] = [_serialise_prediction(p) for p in preds]
        return payload

    @router.post("/run")
    def queue_run(
        session: Session = Depends(session_dep),
    ) -> dict[str, Any]:
        run = BacktestRun(
            started_at=datetime.now(UTC),
            status="running",
            predictions_total=0,
            notes="Queued by dashboard action.",
        )
        session.add(run)
        session.flush()
        return _serialise_run(run)

    return router


__all__ = ["build_router"]
