"""Evaluate Homography Speed Estimation (MAE/RMSE) and Red-Light Violation Detection
using the project's actual `cv_pipeline` modules (`YoloV11Detector`, `_SpeedTracker`,
`ViolationDetector`) on the 3 real Vietnamese traffic overpass videos in `Video/`.

Usage:
    .venv/bin/python scripts/eval_real_videos.py
"""

from __future__ import annotations

import json
import math
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "packages" / "cv-pipeline"))
sys.path.insert(0, str(REPO_ROOT / "packages" / "shared"))

from cv_pipeline.approach_analyzer import _SpeedTracker, pixel_to_world, vehicle_ground_point
from cv_pipeline.regions import ViolationDetector
from cv_pipeline.yolov11_detector import YoloV11Detector

VIDEO_DIR = REPO_ROOT / "Video"
MODEL_PATH = REPO_ROOT / "packages" / "cv-pipeline" / "models" / "best.pt"
OUT_DIR = Path(
    "/home/tutran27/.gemini/antigravity/brain/73c7fe63-0eb6-4382-bd3f-0bd7342fd856/scratch/video_eval"
)


def solve_homography(src_pts: List[Tuple[float, float]], dst_pts: List[Tuple[float, float]]) -> np.ndarray:
    src = np.array(src_pts, dtype=np.float32)
    dst = np.array(dst_pts, dtype=np.float32)
    H, _ = cv2.findHomography(src, dst)
    if H is None:
        raise RuntimeError("cv2.findHomography failed")
    return H


def evaluate_speed_video(
    video_path: Path,
    src_pts: List[Tuple[float, float]],
    dst_pts: List[Tuple[float, float]],
    y_line1_m: float,
    y_line2_m: float,
    x_bounds_m: Tuple[float, float],
    overlay_out: Path,
    conf: float = 0.35,
) -> dict:
    """Run YoloV11Detector + ByteTrack + _SpeedTracker on a video and compare
    per-frame Homography speed estimates against two-line traversal reference speed.
    """
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise FileNotFoundError(f"Cannot open {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    H = solve_homography(src_pts, dst_pts)

    detector = YoloV11Detector(model_path=MODEL_PATH, device="0")
    speed_tracker = _SpeedTracker(fps=fps, homography=H)

    # Track state for two-line reference speed (crossing Y=y_line1_m -> Y=y_line2_m)
    # Also collect all _SpeedTracker samples while track is inside [y_line1_m, y_line2_m].
    track_positions: Dict[int, List[Tuple[int, float, float, float]]] = defaultdict(list)
    track_classes: Dict[int, Counter] = defaultdict(Counter)
    unique_tracks = set()

    frame_idx = 0
    saved_overlay = False
    t0 = time.perf_counter()

    while True:
        ok, frame = cap.read()
        if not ok:
            break

        tracked = detector.track(frame, confidence_threshold=conf)

        for det in tracked:
            unique_tracks.add(det.track_id)
            track_classes[det.track_id][det.class_name] += 1
            spd_mps, world_xy = speed_tracker.update(frame_idx, det.track_id, det.bbox)
            if world_xy is not None:
                wx, wy = world_xy
                if x_bounds_m[0] <= wx <= x_bounds_m[1] and (y_line1_m - 4.0) <= wy <= (y_line2_m + 4.0):
                    track_positions[det.track_id].append((frame_idx, wx, wy, spd_mps * 3.6))

        # Save one clean annotated visualization frame around frame 180
        if not saved_overlay and frame_idx == min(180, total_frames // 4):
            vis = frame.copy()
            poly = np.array(src_pts, dtype=np.int32).reshape((-1, 1, 2))
            cv2.polylines(vis, [poly], True, (0, 255, 255), 3)
            # Project measurement lines back to pixels using H_inv
            H_inv = np.linalg.inv(H)
            for y_m, col, lbl in [(y_line1_m, (0, 255, 0), f"L1 (Y={y_line1_m:.0f}m)"), (y_line2_m, (0, 128, 255), f"L2 (Y={y_line2_m:.0f}m)")]:
                p1 = pixel_to_world(H_inv, x_bounds_m[0], y_m)
                p2 = pixel_to_world(H_inv, x_bounds_m[1], y_m)
                if p1 and p2:
                    cv2.line(vis, (int(p1[0]), int(p1[1])), (int(p2[0]), int(p2[1])), col, 3)
                    cv2.putText(vis, lbl, (int(p1[0]) + 10, int(p1[1]) - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.8, col, 2)
            for det in tracked:
                x1, y1, x2, y2 = [int(v) for v in det.bbox]
                ref_x, ref_y = vehicle_ground_point(det.bbox)
                wxy = pixel_to_world(H, ref_x, ref_y)
                if wxy and x_bounds_m[0] <= wxy[0] <= x_bounds_m[1] and y_line1_m - 3 <= wxy[1] <= y_line2_m + 3:
                    sh = speed_tracker.speed_history.get(det.track_id)
                    spd_kmh = (sum(sh) / len(sh) * 3.6) if sh else 0.0
                    cv2.rectangle(vis, (x1, y1), (x2, y2), (50, 220, 50), 2)
                    cv2.circle(vis, (int(ref_x), int(ref_y)), 4, (0, 0, 255), -1)
                    cv2.putText(vis, f"#{det.track_id} {det.class_name} {spd_kmh:.1f}km/h", (x1, max(20, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)
            overlay_out.parent.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(overlay_out), vis)
            saved_overlay = True

        frame_idx += 1

    wall_s = time.perf_counter() - t0
    cap.release()

    # Compute two-line traversal reference speed vs _SpeedTracker smoothed speed
    D_m = abs(y_line2_m - y_line1_m)
    errors = []
    abs_errors = []
    sq_errors = []
    ref_speeds = []
    est_speeds = []
    per_class_abs_err: Dict[str, List[float]] = defaultdict(list)

    for tid, pts in track_positions.items():
        if len(pts) < 8:
            continue
        # Find exact sub-frame crossing times for Y=y_line1_m and Y=y_line2_m
        t_cross1 = None
        t_cross2 = None
        for i in range(1, len(pts)):
            f0, _, y0, _ = pts[i - 1]
            f1, _, y1, _ = pts[i]
            if y1 == y0:
                continue
            if t_cross1 is None and ((y0 <= y_line1_m <= y1) or (y1 <= y_line1_m <= y0)):
                alpha = (y_line1_m - y0) / (y1 - y0)
                t_cross1 = (f0 + alpha * (f1 - f0)) / fps
            if t_cross2 is None and ((y0 <= y_line2_m <= y1) or (y1 <= y_line2_m <= y0)):
                alpha = (y_line2_m - y0) / (y1 - y0)
                t_cross2 = (f0 + alpha * (f1 - f0)) / fps

        if t_cross1 is None or t_cross2 is None:
            continue
        dt = abs(t_cross2 - t_cross1)
        if dt < 0.4 or dt > 15.0:  # reject unrealistic glitches / stationary
            continue

        v_ref = (D_m / dt) * 3.6  # km/h
        if v_ref < 5.0 or v_ref > 100.0:
            continue

        # Collect _SpeedTracker estimates strictly inside [y_line1_m, y_line2_m]
        zone_est = [
            spd for _, _, wy, spd in pts
            if min(y_line1_m, y_line2_m) <= wy <= max(y_line1_m, y_line2_m) and spd > 0.1
        ]
        if len(zone_est) < 5:
            continue

        v_est = float(np.median(zone_est))
        err = v_est - v_ref
        errors.append(err)
        abs_errors.append(abs(err))
        sq_errors.append(err * err)
        ref_speeds.append(v_ref)
        est_speeds.append(v_est)

        dom_cls = track_classes[tid].most_common(1)[0][0]
        per_class_abs_err[dom_cls].append(abs(err))

    n_eval = len(errors)
    mae = float(np.mean(abs_errors)) if n_eval else 0.0
    rmse = float(math.sqrt(np.mean(sq_errors))) if n_eval else 0.0
    bias = float(np.mean(errors)) if n_eval else 0.0
    within_3 = float(100.0 * sum(1 for e in abs_errors if e <= 3.0) / n_eval) if n_eval else 0.0
    within_5 = float(100.0 * sum(1 for e in abs_errors if e <= 5.0) / n_eval) if n_eval else 0.0

    # Unique class counts across entire video
    video_class_counts = Counter(c.most_common(1)[0][0] for c in track_classes.values())

    return {
        "video": video_path.name,
        "frames_processed": frame_idx,
        "fps_video": round(fps, 2),
        "processing_fps": round(frame_idx / wall_s, 1) if wall_s > 0 else 0.0,
        "wall_time_s": round(wall_s, 2),
        "total_unique_tracks": len(unique_tracks),
        "tracks_by_class": dict(video_class_counts),
        "calibration_distance_m": D_m,
        "evaluated_tracks_crossing_both_lines": n_eval,
        "mean_ref_speed_kmh": round(float(np.mean(ref_speeds)), 2) if n_eval else 0.0,
        "mean_est_speed_kmh": round(float(np.mean(est_speeds)), 2) if n_eval else 0.0,
        "mae_kmh": round(mae, 2),
        "rmse_kmh": round(rmse, 2),
        "bias_kmh": round(bias, 2),
        "within_3_kmh_pct": round(within_3, 1),
        "within_5_kmh_pct": round(within_5, 1),
        "mae_by_class_kmh": {
            k: {"n": len(v), "mae_kmh": round(float(np.mean(v)), 2)}
            for k, v in per_class_abs_err.items()
        },
        "overlay_image": str(overlay_out),
    }


def evaluate_redlight_video(
    video_path: Path,
    stop_line: Tuple[Tuple[float, float], Tuple[float, float]],
    gantry_roi: Tuple[int, int, int, int],
    approach_x_bounds: Tuple[float, float],
    out_dir: Path,
    conf: float = 0.30,
) -> dict:
    """Evaluate red-light violation detection on IMG_9472.MOV using cv_pipeline's ViolationDetector.
    Detects red-light intervals from the gantry traffic signal ROI (HSV red/orange vs green ratio)
    and logs all ViolationDetector events + saves visual evidence frames.
    """
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise FileNotFoundError(f"Cannot open {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    detector = YoloV11Detector(model_path=MODEL_PATH, device="0")

    vdet = ViolationDetector(
        lines=[{"id": "stop_line", "points": [list(stop_line[0]), list(stop_line[1])]}]
    )

    gx1, gy1, gx2, gy2 = gantry_roi
    red_scores: List[float] = []
    frames_red = 0
    frames_green = 0
    red_intervals = []
    in_red = False
    red_start_f = 0

    violations_log = []
    green_crossings = set()
    stopped_during_red = set()

    # Track previous ground points to count lawful green crossings & vehicles waiting during red
    prev_pts: Dict[int, Tuple[float, float]] = {}
    stop_y = stop_line[0][1]

    out_dir.mkdir(parents=True, exist_ok=True)
    saved_ev = 0
    frame_idx = 0
    t0 = time.perf_counter()

    while True:
        ok, frame = cap.read()
        if not ok:
            break

        # Detect traffic light state from gantry ROI (red/orange vs green pixels)
        roi = frame[gy1:gy2, gx1:gx2]
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        # Red/orange mask (H in [0..22] or [165..180], S > 110, V > 140)
        m_red1 = cv2.inRange(hsv, (0, 110, 140), (22, 255, 255))
        m_red2 = cv2.inRange(hsv, (165, 110, 140), (180, 255, 255))
        red_px = int(cv2.countNonZero(m_red1) + cv2.countNonZero(m_red2))
        m_green = cv2.inRange(hsv, (40, 80, 120), (95, 255, 255))
        green_px = int(cv2.countNonZero(m_green))
        red_scores.append(red_px - green_px)

        # Smooth over last 15 frames (~0.5s) to prevent single-frame flicker
        recent_score = float(np.mean(red_scores[-15:]))
        is_red = recent_score > 15.0

        if is_red:
            frames_red += 1
            if not in_red:
                in_red = True
                red_start_f = frame_idx
        else:
            frames_green += 1
            if in_red:
                in_red = False
                if (frame_idx - red_start_f) >= int(fps * 2):
                    red_intervals.append((round(red_start_f / fps, 1), round(frame_idx / fps, 1)))

        tracked = detector.track(frame, confidence_threshold=conf)

        # Filter to right carriageway approaching the intersection
        approach_dets = []
        for det in tracked:
            rx, ry = vehicle_ground_point(det.bbox)
            if approach_x_bounds[0] <= rx <= approach_x_bounds[1]:
                approach_dets.append((det, rx, ry))
                # Track vehicles waiting in front of stop-line during red
                if is_red and stop_y <= ry <= stop_y + 220:
                    stopped_during_red.add(det.track_id)
                # Track lawful crossings during green
                if not is_red and det.track_id in prev_pts:
                    _, py = prev_pts[det.track_id]
                    if py > stop_y >= ry:
                        green_crossings.add(det.track_id)
                prev_pts[det.track_id] = (rx, ry)

        # Feed to ViolationDetector
        signal_phase = "red" if is_red else "green"
        vdet_inputs = [
            {"track_id": det.track_id, "point": (rx, ry)}
            for det, rx, ry in approach_dets
        ]
        det_by_tid = {det.track_id: (det, rx, ry) for det, rx, ry in approach_dets}
        new_viols = vdet.check(vdet_inputs, light_state=signal_phase, frame_idx=frame_idx)
        for ev in new_viols:
            tid = ev["track_id"]
            det, rx, ry = det_by_tid[tid]
            violations_log.append({
                "frame": frame_idx,
                "time_s": round(frame_idx / fps, 2),
                "track_id": tid,
                "class": det.class_name,
                "pos": [round(rx, 1), round(ry, 1)],
            })
            if saved_ev < 6:
                vis = frame.copy()
                cv2.line(vis, (int(stop_line[0][0]), int(stop_line[0][1])), (int(stop_line[1][0]), int(stop_line[1][1])), (0, 0, 255), 3)
                cv2.rectangle(vis, (gx1, gy1), (gx2, gy2), (0, 255, 255), 2)
                x1, y1, x2, y2 = [int(v) for v in det.bbox]
                cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 0, 255), 3)
                cv2.putText(vis, f"RED-LIGHT VIOLATION #{tid} ({det.class_name}) t={frame_idx/fps:.1f}s", (40, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 3)
                cv2.imwrite(str(out_dir / f"violation_{saved_ev + 1}_f{frame_idx}.jpg"), vis)
                saved_ev += 1

        frame_idx += 1

    if in_red and (frame_idx - red_start_f) >= int(fps * 2):
        red_intervals.append((round(red_start_f / fps, 1), round(frame_idx / fps, 1)))

    wall_s = time.perf_counter() - t0
    cap.release()

    return {
        "video": video_path.name,
        "frames_processed": frame_idx,
        "processing_fps": round(frame_idx / wall_s, 1) if wall_s > 0 else 0.0,
        "wall_time_s": round(wall_s, 2),
        "frames_red": frames_red,
        "frames_green": frames_green,
        "detected_red_intervals_s": red_intervals,
        "vehicles_waiting_during_red": len(stopped_during_red),
        "lawful_green_crossings": len(green_crossings),
        "detected_red_light_violations": len(violations_log),
        "violations_sample": violations_log[:15],
        "evidence_dir": str(out_dir),
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    results = {}

    # 1. IMG_9471.MOV — straight 3-lane urban arterial (5 dash cycles = 30m, 1 lane = 3.5m)
    print("\n[1/3] Evaluating Homography speed on IMG_9471.MOV...")
    results["IMG_9471_speed"] = evaluate_speed_video(
        video_path=VIDEO_DIR / "IMG_9471.MOV",
        src_pts=[(1135, 500), (1270, 500), (1530, 950), (1166, 950)],
        dst_pts=[(0.0, 30.0), (3.5, 30.0), (3.5, 0.0), (0.0, 0.0)],
        y_line1_m=5.0,
        y_line2_m=25.0,
        x_bounds_m=(-3.5, 7.5),
        overlay_out=OUT_DIR / "overlay_IMG_9471_homography.jpg",
    )

    # 2. IMG_9470.MOV — oblique 3-lane urban arterial (4 dash cycles = 24m, 2 lanes = 7.0m)
    print("\n[2/3] Evaluating Homography speed on IMG_9470.MOV...")
    results["IMG_9470_speed"] = evaluate_speed_video(
        video_path=VIDEO_DIR / "IMG_9470.MOV",
        src_pts=[(980, 550), (1210, 550), (1085, 950), (485, 950)],
        dst_pts=[(0.0, 24.0), (7.0, 24.0), (7.0, 0.0), (0.0, 0.0)],
        y_line1_m=4.0,
        y_line2_m=20.0,
        x_bounds_m=(-0.5, 10.5),
        overlay_out=OUT_DIR / "overlay_IMG_9470_homography.jpg",
    )

    # 3. IMG_9472.MOV — intersection with gantry traffic lights
    print("\n[3/3] Evaluating Red-Light Violation Detection on IMG_9472.MOV...")
    results["IMG_9472_redlight"] = evaluate_redlight_video(
        video_path=VIDEO_DIR / "IMG_9472.MOV",
        stop_line=((1010.0, 445.0), (1380.0, 445.0)),
        gantry_roi=(1025, 285, 1165, 322),
        approach_x_bounds=(970.0, 1520.0),
        out_dir=OUT_DIR / "redlight_evidence",
    )

    out_json = OUT_DIR / "real_videos_eval_results.json"
    out_json.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n=== REAL VIDEOS EVALUATION SUMMARY ===")
    print(json.dumps(results, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
