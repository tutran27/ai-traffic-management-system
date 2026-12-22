"""API router unit tests (FastAPI TestClient — health, runs, signals unwrap, start rollback)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from adaptive_policy.actuated import ActuatedController
from adaptive_policy.alinea import AlineaRampController
from adaptive_policy.composite import CompositePolicy
from backend.main import app
from backend.services.simulation_service import sim_manager
from shared.types import SimulationStatus


client = TestClient(app)


def test_health_endpoint():
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_signals_targets_unwraps_composite_policy():
    prev_status = sim_manager._status
    prev_policy = sim_manager._policy
    try:
        actuated = ActuatedController()
        alinea = AlineaRampController()
        sim_manager._status = SimulationStatus.RUNNING
        sim_manager._policy = CompositePolicy([actuated, alinea])

        # Arterial node A1 should unwrap to ActuatedController
        res_a1 = client.get("/api/signals/A1/targets")
        assert res_a1.status_code == 200
        body = res_a1.json()
        assert body["policy"] == "ActuatedController"
        assert set(body["directions"].keys()) == {"N", "E", "S", "W"}

        # Ramp meter E1 should NOT unwrap to ActuatedController
        res_e1 = client.get("/api/signals/E1/targets")
        assert res_e1.status_code == 200
        assert res_e1.json()["policy"] == "CompositePolicy"
    finally:
        sim_manager._status = prev_status
        sim_manager._policy = prev_policy


def test_sim_start_error_rolls_back_status_and_returns_500(monkeypatch):
    prev_status = sim_manager._status
    try:
        sim_manager._status = SimulationStatus.IDLE

        async def _boom(config):
            raise RuntimeError("simulated SUMO startup failure")

        monkeypatch.setattr(sim_manager, "_start_sumo", _boom)

        res = client.post("/api/sim/start", json={"network_type": "highway_metered"})
        assert res.status_code == 500
        assert "simulated SUMO startup failure" in res.json()["detail"]
        # Must NOT stay stuck in RUNNING
        assert sim_manager.status == SimulationStatus.STOPPED
    finally:
        sim_manager._status = prev_status
