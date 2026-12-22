"""Unit tests for SQLite DBService (WAL mode, runs, metrics, ON DELETE CASCADE)."""

from __future__ import annotations

import asyncio

from backend.services.db_service import DBService
from shared.types import SimulationConfig


def test_db_service_lifecycle_and_cascade(tmp_path):
    db_file = tmp_path / "test_traffic.db"
    db = DBService(db_path=db_file)

    # Verify WAL journal mode is active
    mode = db._conn.execute("PRAGMA journal_mode;").fetchone()[0]
    assert mode.lower() == "wal"

    cfg = SimulationConfig(network_type="arterial", total_vehicles=1500)
    asyncio.run(db.start_run("run-001", cfg))

    db.enqueue_global_metric({
        "run_id": "run-001",
        "tick": 100,
        "sim_time": 100.0,
        "total_vehicles": 80,
        "total_completed": 10,
        "completed_trips": 10,
        "avg_delay_s": 4.5,
        "avg_trip_time_s": 120.0,
        "avg_control_delay_s": 8.2,
        "control_delay_samples": 25,
        "throughput_veh_per_min": 6.0,
        "total_halting": 5,
    })
    db.enqueue_intersection_metric({
        "run_id": "run-001",
        "tick": 100,
        "sim_time": 100.0,
        "intersection_id": "A1",
        "queue_length_n": 3,
        "queue_length_s": 2,
        "queue_length_e": 1,
        "queue_length_w": 0,
        "total_vehicles": 12,
        "avg_wait_s": 3.1,
        "phase_index": 0,
        "phase_remaining_s": 15.0,
    })

    asyncio.run(db.end_run("run-001", total_ticks=100, status="completed"))

    run = db.get_run("run-001")
    assert run is not None
    assert run["status"] == "completed"
    assert run["total_ticks"] == 100
    assert run["config"]["total_vehicles"] == 1500

    g_hist = db.get_global_metrics("run-001", limit=10)
    i_hist = db.get_intersection_metrics("run-001", intersection_id="A1", limit=10)
    assert len(g_hist) == 1 and g_hist[0]["avg_control_delay_s"] == 8.2
    assert len(i_hist) == 1 and i_hist[0]["queue_length_n"] == 3

    # Delete run -> must cascade delete global_metrics and intersection_metrics
    assert db.delete_run("run-001") is True
    assert db.get_run("run-001") is None
    assert db.get_global_metrics("run-001") == []
    assert db.get_intersection_metrics("run-001") == []
