"""Unit tests for SUMO configs (cross-platform paths) and TripTimeTracker."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import sumo_engine.trip_time as trip_time_mod
from sumo_engine.trip_time import TripTimeTracker


def test_all_sumocfg_files_use_forward_slashes():
    cfg_dir = Path(__file__).resolve().parents[1] / "configs"
    sumocfgs = list(cfg_dir.glob("*.sumocfg"))
    assert len(sumocfgs) >= 5
    for cfg in sumocfgs:
        text = cfg.read_text(encoding="utf-8")
        assert "\\" not in text, f"Windows backslash found in {cfg.name}"


def test_trip_time_tracker_accumulates_average(monkeypatch):
    events = {
        1.0: (["v1", "v2"], []),
        11.0: ([], ["v1"]),      # v1 trip = 10s
        21.0: ([], ["v2"]),      # v2 trip = 20s -> avg = 15s
    }
    cur_t = [0.0]
    fake_traci = SimpleNamespace(
        simulation=SimpleNamespace(
            getDepartedIDList=lambda: events.get(cur_t[0], ([], []))[0],
            getArrivedIDList=lambda: events.get(cur_t[0], ([], []))[1],
        )
    )
    monkeypatch.setattr(trip_time_mod, "traci", fake_traci)

    tracker = TripTimeTracker()
    for t in (1.0, 11.0, 21.0):
        cur_t[0] = t
        tracker.update(t)

    assert tracker.completed_trips == 2
    assert tracker.avg_trip_time_s == 15.0
