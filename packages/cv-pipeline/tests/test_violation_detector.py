"""Unit tests for ViolationDetector (red-light stop-line crossing logic)."""

from __future__ import annotations

from cv_pipeline.regions import ViolationDetector


STOP_LINE = [{"id": "stop_1", "points": [[100.0, 200.0], [300.0, 200.0]]}]


def test_triggers_once_when_crossing_on_red():
    vdet = ViolationDetector(STOP_LINE)
    # Frame 0: before stop line (y = 220)
    assert vdet.check([{"track_id": 1, "point": (200.0, 220.0)}], "red", 0) == []
    # Frame 1: crosses stop line (y = 180) on red -> violation!
    v1 = vdet.check([{"track_id": 1, "point": (200.0, 180.0)}], "red", 1)
    assert len(v1) == 1 and v1[0]["track_id"] == 1 and v1[0]["line_id"] == "stop_1"
    # Frame 2 & 3: jittering back and forth must NOT double-count same track
    assert vdet.check([{"track_id": 1, "point": (200.0, 210.0)}], "red", 2) == []
    assert vdet.check([{"track_id": 1, "point": (200.0, 190.0)}], "red", 3) == []


def test_does_not_trigger_on_green_light():
    vdet = ViolationDetector(STOP_LINE)
    assert vdet.check([{"track_id": 2, "point": (200.0, 220.0)}], "green", 0) == []
    assert vdet.check([{"track_id": 2, "point": (200.0, 180.0)}], "green", 1) == []


def test_ignores_crossing_outside_segment_span():
    vdet = ViolationDetector(STOP_LINE)
    # x = 500 is far outside [100, 300]
    assert vdet.check([{"track_id": 3, "point": (500.0, 220.0)}], "red", 0) == []
    assert vdet.check([{"track_id": 3, "point": (500.0, 180.0)}], "red", 1) == []


def test_ignores_stationary_jitter_on_same_side():
    vdet = ViolationDetector(STOP_LINE)
    for f, y in enumerate([205.0, 202.0, 206.0, 201.0, 204.0]):
        assert vdet.check([{"track_id": 4, "point": (200.0, y)}], "red", f) == []
