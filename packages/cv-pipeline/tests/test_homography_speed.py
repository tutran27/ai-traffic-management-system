"""Unit tests for Homography projection and _SpeedTracker (cv-pipeline)."""

from __future__ import annotations

import math
import numpy as np

from cv_pipeline.approach_analyzer import _SpeedTracker, pixel_to_world, vehicle_ground_point
from cv_pipeline.calibration import homography_from_params


def test_vehicle_ground_point_is_50pct_x_85pct_y():
    rx, ry = vehicle_ground_point((100.0, 200.0, 200.0, 300.0))
    assert math.isclose(rx, 150.0)
    assert math.isclose(ry, 285.0)


def test_pixel_to_world_identity_homography():
    H = np.eye(3, dtype=np.float64)
    wx, wy = pixel_to_world(H, 12.5, 34.0)
    assert math.isclose(wx, 12.5)
    assert math.isclose(wy, 34.0)


def test_speed_tracker_exact_constant_velocity():
    # Scale H: 10 pixels = 1 meter -> world_y = pixel_y / 10
    H = np.array([
        [0.1, 0.0, 0.0],
        [0.0, 0.1, 0.0],
        [0.0, 0.0, 1.0],
    ], dtype=np.float64)
    fps = 30.0
    tracker = _SpeedTracker(fps=fps, homography=H)

    # True speed = 10.0 m/s (36 km/h) -> 10 m/s / 30 fps = 1/3 m/frame = 10/3 px/frame
    dy_px = 10.0 / 3.0
    spd = 0.0
    for f in range(10):
        y1 = 100.0 + f * dy_px
        bbox = (50.0, y1, 90.0, y1 + 40.0)
        spd, world_xy = tracker.update(frame_idx=f, track_id=7, bbox_xyxy=bbox)
        assert world_xy is not None

    assert abs(spd - 10.0) < 1e-4


def test_homography_from_camera_params_returns_3x3():
    H = homography_from_params(
        x=0.0, y=0.0, z=8.0,
        pitch=-25.0, yaw=0.0, roll=0.0,
        width=1920, height=1080, fov=60.0,
    )
    assert H is not None
    assert H.shape == (3, 3)
