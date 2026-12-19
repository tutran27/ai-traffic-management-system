"""SQLite-backed simulation run and metrics store.

Zero-config local persistence using Python's built-in sqlite3 module.
Stores simulation runs, global metrics, and per-intersection metrics on disk.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "traffic.db"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    policy_type TEXT NOT NULL,
    network_type TEXT,
    config_json TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    total_ticks INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'running'
);

CREATE INDEX IF NOT EXISTS idx_runs_started_at
    ON runs (started_at DESC);

CREATE TABLE IF NOT EXISTS global_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    tick INTEGER NOT NULL,
    sim_time REAL NOT NULL,
    total_vehicles INTEGER NOT NULL DEFAULT 0,
    total_completed INTEGER NOT NULL DEFAULT 0,
    completed_trips INTEGER NOT NULL DEFAULT 0,
    avg_delay_s REAL NOT NULL DEFAULT 0.0,
    avg_trip_time_s REAL NOT NULL DEFAULT 0.0,
    avg_control_delay_s REAL NOT NULL DEFAULT 0.0,
    control_delay_samples INTEGER NOT NULL DEFAULT 0,
    throughput_veh_per_min REAL NOT NULL DEFAULT 0.0,
    total_halting INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_global_metrics_run_tick
    ON global_metrics (run_id, tick);

CREATE TABLE IF NOT EXISTS intersection_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    tick INTEGER NOT NULL,
    sim_time REAL NOT NULL,
    intersection_id TEXT NOT NULL,
    queue_length_n INTEGER NOT NULL DEFAULT 0,
    queue_length_s INTEGER NOT NULL DEFAULT 0,
    queue_length_e INTEGER NOT NULL DEFAULT 0,
    queue_length_w INTEGER NOT NULL DEFAULT 0,
    total_vehicles INTEGER NOT NULL DEFAULT 0,
    avg_wait_s REAL NOT NULL DEFAULT 0.0,
    phase_index INTEGER NOT NULL DEFAULT 0,
    phase_remaining_s REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_intersection_metrics_run_tick
    ON intersection_metrics (run_id, tick);

CREATE INDEX IF NOT EXISTS idx_intersection_metrics_run_int_tick
    ON intersection_metrics (run_id, intersection_id, tick);
"""


class DBService:
    """Thread-safe SQLite store for simulation runs and time-series metrics."""

    def __init__(self, db_path: Optional[str | Path] = None) -> None:
        env_path = os.getenv("DB_PATH")
        self._db_path = Path(db_path or env_path or DEFAULT_DB_PATH)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._current_run_id: Optional[str] = None
        self._conn = self._connect()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(SCHEMA_SQL)
            self._conn.commit()

    @property
    def db_path(self) -> Path:
        return self._db_path

    @property
    def is_enabled(self) -> bool:
        return True

    def _resolve_run_id(self, run_id: Optional[str]) -> Optional[str]:
        if run_id:
            return run_id
        if self._current_run_id:
            return self._current_run_id
        row = self._conn.execute(
            "SELECT id FROM runs ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
        return row["id"] if row else None

    @staticmethod
    def _serialize_run(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "policy_type": row["policy_type"],
            "network_type": row["network_type"],
            "config": json.loads(row["config_json"]),
            "started_at": row["started_at"],
            "ended_at": row["ended_at"],
            "total_ticks": row["total_ticks"],
            "status": row["status"],
        }

    async def start_run(self, run_id: str, config: Any) -> str:
        """Register a new simulation run."""
        self._current_run_id = run_id
        cfg_dict = (
            config.model_dump(mode="json")
            if hasattr(config, "model_dump")
            else dict(config)
        )
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO runs (
                    id, policy_type, network_type, config_json,
                    started_at, ended_at, total_ticks, status
                ) VALUES (?, ?, ?, ?, ?, NULL, 0, 'running')
                """,
                (
                    run_id,
                    cfg_dict.get("policy_type", "unknown"),
                    cfg_dict.get("network_type"),
                    json.dumps(cfg_dict),
                    now,
                ),
            )
            self._conn.commit()
        return run_id

    async def end_run(
        self,
        run_id: Optional[str],
        total_ticks: int,
        status: str = "completed",
    ) -> None:
        """Mark a run as finished."""
        rid = run_id or self._current_run_id
        if not rid:
            return
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._conn.execute(
                """
                UPDATE runs
                SET ended_at = ?, total_ticks = ?, status = ?
                WHERE id = ?
                """,
                (now, total_ticks, status, rid),
            )
            self._conn.commit()

    def enqueue_intersection_metric(self, row: dict[str, Any]) -> None:
        """Persist an intersection metrics snapshot."""
        rid = row.get("run_id") or self._current_run_id
        if not rid:
            return
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO intersection_metrics (
                    run_id, tick, sim_time, intersection_id,
                    queue_length_n, queue_length_s, queue_length_e, queue_length_w,
                    total_vehicles, avg_wait_s, phase_index, phase_remaining_s,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rid,
                    int(row.get("tick", 0)),
                    float(row.get("sim_time", 0.0)),
                    str(row.get("intersection_id", "")),
                    int(row.get("queue_length_n", 0)),
                    int(row.get("queue_length_s", 0)),
                    int(row.get("queue_length_e", 0)),
                    int(row.get("queue_length_w", 0)),
                    int(row.get("total_vehicles", 0)),
                    float(row.get("avg_wait_s", 0.0)),
                    int(row.get("phase_index", 0)),
                    float(row.get("phase_remaining_s", 0.0)),
                    now,
                ),
            )
            self._conn.commit()

    def enqueue_global_metric(self, row: dict[str, Any]) -> None:
        """Persist a global metrics snapshot."""
        rid = row.get("run_id") or self._current_run_id
        if not rid:
            return
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO global_metrics (
                    run_id, tick, sim_time,
                    total_vehicles, total_completed, completed_trips,
                    avg_delay_s, avg_trip_time_s, avg_control_delay_s,
                    control_delay_samples, throughput_veh_per_min, total_halting,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rid,
                    int(row.get("tick", 0)),
                    float(row.get("sim_time", 0.0)),
                    int(row.get("total_vehicles", 0)),
                    int(row.get("total_completed", 0)),
                    int(row.get("completed_trips", 0)),
                    float(row.get("avg_delay_s", 0.0)),
                    float(row.get("avg_trip_time_s", 0.0)),
                    float(row.get("avg_control_delay_s", 0.0)),
                    int(row.get("control_delay_samples", 0)),
                    float(row.get("throughput_veh_per_min", 0.0)),
                    int(row.get("total_halting", 0)),
                    now,
                ),
            )
            self._conn.commit()

    def get_global_metrics(
        self,
        run_id: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Retrieve historical global metrics for a run (or the latest run)."""
        with self._lock:
            rid = self._resolve_run_id(run_id)
            if not rid:
                return []
            rows = self._conn.execute(
                """
                SELECT
                    run_id, tick, sim_time,
                    total_vehicles, total_completed, completed_trips,
                    avg_delay_s, avg_trip_time_s, avg_control_delay_s,
                    control_delay_samples, throughput_veh_per_min, total_halting
                FROM (
                    SELECT *
                    FROM global_metrics
                    WHERE run_id = ?
                    ORDER BY tick DESC, id DESC
                    LIMIT ?
                )
                ORDER BY tick ASC, id ASC
                """,
                (rid, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_intersection_metrics(
        self,
        run_id: Optional[str] = None,
        intersection_id: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Retrieve historical per-intersection metrics for a run."""
        with self._lock:
            rid = self._resolve_run_id(run_id)
            if not rid:
                return []
            if intersection_id:
                rows = self._conn.execute(
                    """
                    SELECT
                        run_id, tick, sim_time, intersection_id,
                        queue_length_n, queue_length_s, queue_length_e, queue_length_w,
                        total_vehicles, avg_wait_s, phase_index, phase_remaining_s
                    FROM (
                        SELECT *
                        FROM intersection_metrics
                        WHERE run_id = ? AND intersection_id = ?
                        ORDER BY tick DESC, id DESC
                        LIMIT ?
                    )
                    ORDER BY tick ASC, id ASC
                    """,
                    (rid, intersection_id, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT
                        run_id, tick, sim_time, intersection_id,
                        queue_length_n, queue_length_s, queue_length_e, queue_length_w,
                        total_vehicles, avg_wait_s, phase_index, phase_remaining_s
                    FROM (
                        SELECT *
                        FROM intersection_metrics
                        WHERE run_id = ?
                        ORDER BY tick DESC, id DESC
                        LIMIT ?
                    )
                    ORDER BY tick ASC, id ASC
                    """,
                    (rid, limit),
                ).fetchall()
            return [dict(r) for r in rows]

    def get_run(self, run_id: Optional[str] = None) -> Optional[dict[str, Any]]:
        """Retrieve run metadata."""
        with self._lock:
            rid = self._resolve_run_id(run_id)
            if not rid:
                return None
            row = self._conn.execute(
                "SELECT * FROM runs WHERE id = ?",
                (rid,),
            ).fetchone()
            return self._serialize_run(row) if row else None

    def list_runs(self, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        """List recent simulation runs ordered newest first."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM runs
                ORDER BY started_at DESC
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ).fetchall()
            return [self._serialize_run(r) for r in rows]

    def delete_run(self, run_id: str) -> bool:
        """Delete a run and its associated metrics."""
        with self._lock:
            cur = self._conn.execute("DELETE FROM runs WHERE id = ?", (run_id,))
            self._conn.commit()
            if self._current_run_id == run_id:
                self._current_run_id = None
            return cur.rowcount > 0

    async def flush(self) -> None:
        """Commit any pending transactions."""
        with self._lock:
            self._conn.commit()

    def close(self) -> None:
        """Close the SQLite connection cleanly."""
        with self._lock:
            self._conn.commit()
            self._conn.close()


db_service = DBService()
