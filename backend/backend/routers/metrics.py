"""Metrics endpoints."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException

from ..services.db_service import db_service
from ..services.simulation_service import sim_manager

router = APIRouter()


@router.get("/current")
async def get_current_metrics():
    """Get the most recent per-tick snapshot.

    Returns the last tick data as long as a run exists — whether the sim
    is still running, paused, or has just finished. That lets callers grab
    final metrics of a completed run without racing the termination.
    """
    last_tick = sim_manager.last_tick_data
    if last_tick is None:
        raise HTTPException(400, "No simulation data available yet.")

    return {
        "run_id": sim_manager.get_info().run_id,
        "status": sim_manager.status.value,
        "tick": last_tick.tick,
        "sim_time": last_tick.sim_time,
        "metrics": last_tick.metrics.model_dump(),
        "intersections": [i.model_dump() for i in last_tick.intersections],
    }


@router.get("/history")
async def get_metrics_history(run_id: Optional[str] = None, limit: int = 100):
    """Get historical metrics for the current or specified simulation run."""
    history = db_service.get_global_metrics(run_id=run_id, limit=limit)
    resolved_run_id = run_id or (history[0]["run_id"] if history else sim_manager.get_info().run_id)
    return {
        "run_id": resolved_run_id,
        "count": len(history),
        "history": history,
    }


@router.get("/intersections")
async def get_intersection_metrics_history(
    run_id: Optional[str] = None,
    intersection_id: Optional[str] = None,
    limit: int = 100,
):
    """Get historical per-intersection metrics for the current or specified run."""
    history = db_service.get_intersection_metrics(
        run_id=run_id,
        intersection_id=intersection_id,
        limit=limit,
    )
    resolved_run_id = run_id or (history[0]["run_id"] if history else sim_manager.get_info().run_id)
    return {
        "run_id": resolved_run_id,
        "intersection_id": intersection_id,
        "count": len(history),
        "history": history,
    }
