"""Unit tests for shared Pydantic schemas and defaults."""

from __future__ import annotations

from shared.types import AlineaPolicyParams, PolicyType, QueueLengths, SimulationConfig


def test_simulation_config_defaults():
    cfg = SimulationConfig()
    assert cfg.total_vehicles > 0
    assert cfg.policy_type in list(PolicyType)


def test_alinea_params_sane_bounds():
    p = AlineaPolicyParams()
    assert 0 < p.r_min_vph < p.r_max_vph
    assert 0 < p.target_occupancy_pct < 100
    assert p.queue_max_veh > 0


def test_queue_lengths_defaults_to_zero():
    q = QueueLengths()
    assert q.N == 0 and q.S == 0 and q.E == 0 and q.W == 0
