"""Simulation runs history endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from ..services.db_service import db_service

router = APIRouter()


@router.get("")
async def list_runs(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    """List saved simulation runs ordered newest first."""
    runs = db_service.list_runs(limit=limit, offset=offset)
    return {
        "count": len(runs),
        "runs": runs,
    }


@router.get("/{run_id}")
async def get_run(run_id: str):
    """Get metadata for a specific simulation run."""
    run = db_service.get_run(run_id=run_id)
    if run is None:
        raise HTTPException(404, f"Run '{run_id}' not found.")
    return run


@router.delete("/{run_id}")
async def delete_run(run_id: str):
    """Delete a simulation run and all of its stored metrics."""
    deleted = db_service.delete_run(run_id=run_id)
    if not deleted:
        raise HTTPException(404, f"Run '{run_id}' not found.")
    return {"deleted": True, "run_id": run_id}
