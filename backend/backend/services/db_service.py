"""Lightweight in-memory simulation run and metrics store.

Replaces external database dependencies with zero-config local storage.
Holds recent run metadata and time-series metrics snapshots in memory.
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from typing import Any, Optional


class DBService:
    """Simple in-memory store for simulation runs and metrics."""

    def __init__(self, max_history_per_run: int = 500) -> None:
        self._max_history = max_history_per_run
        self._runs: dict[str, dict[str, Any]] = {}
        self._global_metrics: dict[str, deque[dict[str, Any]]] = {}
        self._intersection_metrics: dict[str, deque[dict[str, Any]]] = {}
        self._current_run_id: Optional[str] = None

    @property
    def is_enabled(self) -> bool:
        return True

    async def start_run(self, run_id: str, config: Any) -> str:
        """Register a new simulation run."""
        self._current_run_id = run_id
        cfg_dict = config.model_dump(mode="json") if hasattr(config, "model_dump") else dict(config)
        self._runs[run_id] = {
            "id": run_id,
            "policy_type": cfg_dict.get("policy_type", "unknown"),
            "config": cfg_dict,
            "started_at": datetime.now(timezone.utc).isoformat(),
            "ended_at": None,
            "total_ticks": 0,
            "status": "running",
        }
        self._global_metrics[run_id] = deque(maxlen=self._max_history)
        self._intersection_metrics[run_id] = deque(maxlen=self._max_history)
        return run_id

    async def end_run(self, run_id: Optional[str], total_ticks: int, status: str = "completed") -> None:
        """Mark a run as finished."""
        rid = run_id or self._current_run_id
        if rid and rid in self._runs:
            self._runs[rid]["ended_at"] = datetime.now(timezone.utc).isoformat()
            self._runs[rid]["total_ticks"] = total_ticks
            self._runs[rid]["status"] = status

    def enqueue_intersection_metric(self, row: dict[str, Any]) -> None:
        """Buffer intersection metrics snapshot."""
        rid = row.get("run_id") or self._current_run_id
        if rid:
            if rid not in self._intersection_metrics:
                self._intersection_metrics[rid] = deque(maxlen=self._max_history)
            self._intersection_metrics[rid].append(row)

    def enqueue_global_metric(self, row: dict[str, Any]) -> None:
        """Buffer global metrics snapshot."""
        rid = row.get("run_id") or self._current_run_id
        if rid:
            if rid not in self._global_metrics:
                self._global_metrics[rid] = deque(maxlen=self._max_history)
            self._global_metrics[rid].append(row)

    def get_global_metrics(self, run_id: Optional[str] = None, limit: int = 100) -> list[dict[str, Any]]:
        """Retrieve historical global metrics for a run (or the latest run)."""
        rid = run_id or self._current_run_id
        if not rid or rid not in self._global_metrics:
            return []
        items = list(self._global_metrics[rid])
        return items[-limit:]

    def get_run(self, run_id: Optional[str] = None) -> Optional[dict[str, Any]]:
        """Retrieve run info."""
        rid = run_id or self._current_run_id
        return self._runs.get(rid) if rid else None

    async def flush(self) -> None:
        """No-op flush for in-memory store."""
        pass


db_service = DBService()
