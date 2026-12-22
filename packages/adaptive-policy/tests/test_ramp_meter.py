"""Unit tests for RampMeterController (Hysteresis, Spillback Override, Backpressure)."""

from __future__ import annotations

from types import SimpleNamespace

from adaptive_policy.ramp_meter import MeterTuning, RampMeterController
from shared.types import IntersectionState, QueueLengths


def _fake_traci(speed_mps: float):
    return SimpleNamespace(
        lane=SimpleNamespace(getLastStepMeanSpeed=lambda lid: speed_mps)
    )


def _meter_state(tl_id: str = "E1", phase: int = 0, svc_queue: int = 0) -> IntersectionState:
    q = QueueLengths(W=svc_queue) if tl_id in ("E1", "E2") else QueueLengths(E=svc_queue)
    return IntersectionState(
        id=tl_id,
        signal_state="GG",
        phase_index=phase,
        phase_remaining_s=5.0,
        queue_lengths=q,
        vehicle_count=svc_queue,
        avg_wait_s=0.0,
    )


METER_INFO = {"E1": {"downstream_lanes": ["hwy_E_s2_0"]}}


def test_hysteresis_prevents_chattering_in_deadband():
    tuning = MeterTuning(speed_enter_metered_mps=15.5, speed_exit_metered_mps=18.0, detector_window_s=1.0)
    ctrl = RampMeterController(traci_module=_fake_traci(20.0), tuning=tuning, meter_info=METER_INFO)

    # Free flow (20 m/s) -> free
    d1 = ctrl.decide([_meter_state("E1", phase=0)], sim_time=1.0)
    assert d1.commands and d1.commands[0].duration_s == tuning.green_when_free

    # Speed drops into deadband (16.5 m/s, between 15.5 and 18.0) -> stays free
    ctrl.traci = _fake_traci(16.5)
    ctrl.decide([_meter_state("E1", phase=0)], sim_time=3.0)
    assert ctrl._state["E1"].mode == "free"

    # Speed drops below lower threshold (14.0 m/s < 15.5) -> enters metered
    ctrl.traci = _fake_traci(14.0)
    d3 = ctrl.decide([_meter_state("E1", phase=0)], sim_time=5.0)
    assert ctrl._state["E1"].mode == "metered"
    assert d3.commands and d3.commands[0].duration_s == tuning.green_when_metered

    # Speed recovers into deadband (17.0 m/s < 18.0) -> stays metered (no chattering!)
    ctrl.traci = _fake_traci(17.0)
    ctrl.decide([_meter_state("E1", phase=0)], sim_time=7.0)
    assert ctrl._state["E1"].mode == "metered"

    # Speed exceeds upper threshold (19.0 m/s > 18.0) -> exits back to free
    ctrl.traci = _fake_traci(19.0)
    d5 = ctrl.decide([_meter_state("E1", phase=0)], sim_time=9.0)
    assert ctrl._state["E1"].mode == "free"
    assert d5.commands and d5.commands[0].duration_s == tuning.green_when_free


def test_spillback_queue_override_forces_free_mode():
    tuning = MeterTuning(svc_queue_override=20, detector_window_s=1.0)
    ctrl = RampMeterController(traci_module=_fake_traci(10.0), tuning=tuning, meter_info=METER_INFO)

    # Slow mainline -> metered
    ctrl.decide([_meter_state("E1", phase=0, svc_queue=5)], sim_time=1.0)
    assert ctrl._state["E1"].mode == "metered"

    # Ramp queue hits 20 -> forced free override
    d = ctrl.decide([_meter_state("E1", phase=0, svc_queue=20)], sim_time=2.0)
    assert ctrl._state["E1"].mode == "free"
    assert d.commands and d.commands[0].duration_s == tuning.green_when_free


def test_arterial_backpressure_forces_metered_unless_spillback():
    tuning = MeterTuning(svc_queue_override=20)
    ctrl = RampMeterController(traci_module=_fake_traci(25.0), tuning=tuning, meter_info=METER_INFO)

    ctrl.arterial_backpressure = True
    ctrl.decide([_meter_state("E1", phase=0, svc_queue=4)], sim_time=1.0)
    assert ctrl._state["E1"].mode == "metered"

    # Spillback still takes safety precedence over arterial backpressure
    ctrl.decide([_meter_state("E1", phase=0, svc_queue=22)], sim_time=2.0)
    assert ctrl._state["E1"].mode == "free"
