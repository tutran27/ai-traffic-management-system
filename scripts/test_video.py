"""Run YOLOv11 vehicle detection and ByteTrack tracking on a video or camera stream.

Usage examples:
    # 1. Test on a video file and save output:
    python scripts/test_video.py --source path/to/input.mp4 --output output.mp4

    # 2. Test and display live window (press 'q' to quit):
    python scripts/test_video.py --source path/to/input.mp4 --show

    # 3. Test with the 7-class emergency model:
    python scripts/test_video.py --source path/to/input.mp4 --model packages/cv-pipeline/models/best_yolo11m_backup.pt --show

    # 4. Test live webcam:
    python scripts/test_video.py --source 0 --show
"""

from __future__ import annotations

import argparse
import sys
import time
from collections import defaultdict, deque
from pathlib import Path

import cv2
import numpy as np
from tqdm import tqdm

# Add cv-pipeline package to Python path
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "packages" / "cv-pipeline"))

try:
    from cv_pipeline.yolov11_detector import YoloV11Detector
    from cv_pipeline.classes import is_emergency
except ImportError as err:
    print(f"Error importing cv_pipeline: {err}")
    print("Please make sure packages/cv-pipeline is available.")
    sys.exit(1)


# Color map for classes (BGR format for OpenCV)
CLASS_COLORS: dict[str, tuple[int, int, int]] = {
    "ambulance": (0, 0, 255),       # Bright Red
    "police_car": (255, 0, 180),     # Bright Pink/Magenta
    "fire_truck": (0, 69, 255),      # Orange-Red
    "car": (240, 160, 40),           # Bright Cyan-Blue
    "bus": (0, 200, 255),           # Amber Yellow
    "truck": (180, 50, 200),        # Purple
    "motorbike": (50, 220, 50),     # Lime Green
    "bike": (50, 200, 150),         # Sea Green
}
DEFAULT_COLOR = (200, 200, 200)     # Gray


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run vehicle detection & ByteTrack tracking on video/webcam."
    )
    parser.add_argument(
        "--source",
        type=str,
        required=True,
        help="Path to video file (.mp4, .avi, etc.) or camera index ('0' for webcam).",
    )
    parser.add_argument(
        "--model",
        type=str,
        default="packages/cv-pipeline/models/best.pt",
        help="Path to YOLOv11 model weights (.pt). Defaults to packages/cv-pipeline/models/best.pt",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Path to save the annotated video (e.g. output.mp4). Optional.",
    )
    parser.add_argument(
        "--conf",
        type=float,
        default=0.35,
        help="Confidence threshold for detections (default: 0.35).",
    )
    parser.add_argument(
        "--iou",
        type=float,
        default=0.5,
        help="IoU threshold for NMS and tracking (default: 0.5).",
    )
    parser.add_argument(
        "--no-track",
        action="store_true",
        help="Disable ByteTrack and run raw detection only.",
    )
    parser.add_argument(
        "--trail-length",
        type=int,
        default=30,
        help="Number of historical frames to draw tracking trajectory trail (default: 30).",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=None,
        help="Process only N seconds of the video (e.g. 15.0). Optional.",
    )
    parser.add_argument(
        "--start-sec",
        type=float,
        default=0.0,
        help="Start processing from second N (default: 0.0).",
    )
    parser.add_argument(
        "--max-frames",
        type=int,
        default=None,
        help="Process at most N frames. Optional.",
    )
    parser.add_argument(
        "--show",
        action="store_true",
        help="Display the video in a live window while processing (press 'q' to exit).",
    )
    parser.add_argument(
        "--device",
        type=str,
        default=None,
        help="Inference device: '0' for CUDA GPU, 'cpu' for CPU (default: auto).",
    )
    return parser.parse_args()


def draw_hud(
    frame: np.ndarray,
    fps: float,
    class_counts: dict[str, int],
    total_active_tracks: int,
    model_name: str,
) -> None:
    """Draw a clean semi-transparent performance HUD on the top-left of the frame."""
    h, w = frame.shape[:2]
    hud_w, hud_h = 320, 110 + len(class_counts) * 20
    
    # Semi-transparent dark overlay box
    overlay = frame.copy()
    cv2.rectangle(overlay, (10, 10), (10 + hud_w, 10 + hud_h), (15, 23, 42), -1)
    cv2.addWeighted(overlay, 0.75, frame, 0.25, 0, frame)
    cv2.rectangle(frame, (10, 10), (10 + hud_w, 10 + hud_h), (71, 85, 105), 1)

    # Title & FPS
    cv2.putText(
        frame,
        f"TRAFFIC AI VISION | {fps:.1f} FPS",
        (22, 35),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.58,
        (0, 255, 200),
        2,
        cv2.LINE_AA,
    )
    cv2.putText(
        frame,
        f"Model: {model_name}",
        (22, 58),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.42,
        (200, 200, 200),
        1,
        cv2.LINE_AA,
    )
    cv2.putText(
        frame,
        f"Active Track IDs: {total_active_tracks}",
        (22, 78),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.45,
        (255, 255, 255),
        1,
        cv2.LINE_AA,
    )

    # Class counts breakdown
    y = 100
    for cname, count in sorted(class_counts.items(), key=lambda x: -x[1]):
        color = CLASS_COLORS.get(cname, DEFAULT_COLOR)
        cv2.circle(frame, (28, y - 4), 4, color, -1)
        cv2.putText(
            frame,
            f"{cname.replace('_', ' ').capitalize()}: {count}",
            (42, y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (240, 240, 240),
            1,
            cv2.LINE_AA,
        )
        y += 20


def main() -> None:
    args = parse_args()

    # Determine input source: integer camera index or video file path
    source_is_cam = args.source.isdigit()
    src_input = int(args.source) if source_is_cam else str(Path(args.source).resolve())

    if not source_is_cam and not Path(src_input).is_file():
        print(f"Error: Input video file not found at '{src_input}'")
        sys.exit(1)

    # Initialize video capture
    cap = cv2.VideoCapture(src_input)
    if not cap.isOpened():
        print(f"Error: Could not open video source '{args.source}'")
        sys.exit(1)

    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) if not source_is_cam else 0

    print("=" * 60)
    print(f"Video Source      : {args.source}")
    print(f"Resolution        : {width} x {height}")
    print(f"Source FPS        : {src_fps:.1f}")
    if total_frames > 0:
        print(f"Total Frames      : {total_frames}")
    print(f"Model Path        : {args.model}")
    print(f"Confidence Thresh : {args.conf}")
    print(f"Tracking Enabled  : {not args.no_track} (ByteTrack)")
    if args.output:
        print(f"Output Video Path : {args.output}")
    print("=" * 60)

    # Load YOLOv11 Detector
    model_path = Path(args.model).resolve()
    if not model_path.is_file():
        print(f"Error: Model weights not found at '{model_path}'")
        sys.exit(1)

    detector = YoloV11Detector(
        model_path=str(model_path),
        device=args.device,
        iou=args.iou,
    )
    detector.load()

    # Prepare Video Writer if requested
    writer = None
    if args.output:
        out_p = Path(args.output).resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        # Use mp4v or avc1
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(out_p), fourcc, src_fps, (width, height))

    # Trajectory history for active track IDs: {track_id: deque([(x, y), ...])}
    trail_history: dict[int, deque[tuple[int, int]]] = defaultdict(
        lambda: deque(maxlen=args.trail_length)
    )

    frame_count = 0
    t_start = time.perf_counter()
    prev_time = t_start
    smooth_fps = src_fps

    # Seek to start second if requested
    if args.start_sec > 0:
        start_frame = int(args.start_sec * src_fps)
        cap.set(cv2.CAP_PROP_POS_FRAMES, start_frame)
        print(f"Seeking to second : {args.start_sec:.1f}s (Frame #{start_frame})")

    # Determine maximum frames to process
    max_frames = args.max_frames
    if args.duration is not None and args.duration > 0:
        frames_from_dur = int(args.duration * src_fps)
        max_frames = min(max_frames, frames_from_dur) if max_frames is not None else frames_from_dur

    pbar_total = max_frames if max_frames is not None else (total_frames if total_frames > 0 else None)
    if max_frames is not None:
        print(f"Target Duration   : {max_frames / src_fps:.1f}s ({max_frames} frames)")

    pbar = tqdm(total=pbar_total, desc="Processing Video", unit="frame")

    try:
        while True:
            if max_frames is not None and frame_count >= max_frames:
                break

            ret, frame = cap.read()
            if not ret:
                break

            frame_count += 1
            cur_time = time.perf_counter()
            instant_fps = 1.0 / max(cur_time - prev_time, 1e-6)
            prev_time = cur_time
            smooth_fps = 0.9 * smooth_fps + 0.1 * instant_fps

            class_counts: dict[str, int] = defaultdict(int)
            active_track_ids = set()

            if not args.no_track:
                # Stateful tracking with ByteTrack
                tracks = detector.track(frame, confidence_threshold=args.conf)
                for trk in tracks:
                    cname = trk.class_name
                    class_counts[cname] += 1
                    tid = trk.track_id
                    active_track_ids.add(tid)
                    x1, y1, x2, y2 = map(int, trk.bbox)

                    # Center bottom anchor point for trail
                    cx = (x1 + x2) // 2
                    cy = y2
                    if tid >= 0:
                        trail_history[tid].append((cx, cy))

                    color = CLASS_COLORS.get(cname, DEFAULT_COLOR)
                    emergency = trk.is_emergency

                    # Bounding Box
                    box_thick = 3 if emergency else 2
                    cv2.rectangle(frame, (x1, y1), (x2, y2), color, box_thick)

                    # Draw trail
                    if tid >= 0 and len(trail_history[tid]) > 1:
                        pts = np.array(list(trail_history[tid]), dtype=np.int32)
                        cv2.polylines(frame, [pts], isClosed=False, color=color, thickness=2, lineType=cv2.LINE_AA)

                    # Label with track ID and Confidence
                    badge = f"[EV] " if emergency else ""
                    label = f"#{tid} {badge}{cname} {trk.confidence:.2f}"
                    
                    (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
                    label_y = max(y1 - 6, th + 4)
                    # Label background pill
                    cv2.rectangle(
                        frame,
                        (x1, label_y - th - 3),
                        (x1 + tw + 6, label_y + 3),
                        color,
                        -1,
                    )
                    cv2.putText(
                        frame,
                        label,
                        (x1 + 3, label_y - 1),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.45,
                        (0, 0, 0) if not emergency else (255, 255, 255),
                        1,
                        cv2.LINE_AA,
                    )
            else:
                # Raw detection only without ByteTrack
                dets = detector.detect(frame, confidence_threshold=args.conf)
                for det in dets:
                    cname = det.class_name
                    class_counts[cname] += 1
                    x1, y1, x2, y2 = map(int, det.bbox)
                    color = CLASS_COLORS.get(cname, DEFAULT_COLOR)
                    emergency = is_emergency(cname)

                    cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                    label = f"{cname} {det.confidence:.2f}"
                    (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
                    label_y = max(y1 - 6, th + 4)
                    cv2.rectangle(frame, (x1, label_y - th - 3), (x1 + tw + 6, label_y + 3), color, -1)
                    cv2.putText(frame, label, (x1 + 3, label_y - 1), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)

            # Cleanup expired track trails
            if not args.no_track and frame_count % 30 == 0:
                expired = [tid for tid in trail_history if tid not in active_track_ids]
                for tid in expired:
                    del trail_history[tid]

            # Draw HUD
            draw_hud(
                frame=frame,
                fps=smooth_fps,
                class_counts=class_counts,
                total_active_tracks=len(active_track_ids),
                model_name=model_path.name,
            )

            # Write output frame
            if writer is not None:
                writer.write(frame)

            # Interactive Display Window
            if args.show:
                cv2.imshow("TRaffic AI - YOLOv11 & ByteTrack Video Test", frame)
                key = cv2.waitKey(1) & 0xFF
                if key == ord("q") or key == 27:  # 'q' or ESC
                    print("\nUser requested exit.")
                    break

            pbar.update(1)

    except KeyboardInterrupt:
        print("\nInterrupted by user.")
    finally:
        cap.release()
        if writer is not None:
            writer.release()
        if args.show:
            cv2.destroyAllWindows()
        pbar.close()

    total_time = max(time.perf_counter() - t_start, 1e-6)
    avg_fps = frame_count / total_time
    print("=" * 60)
    print("PROCESSING COMPLETED")
    print(f"Total Frames Processed : {frame_count}")
    print(f"Total Time             : {total_time:.2f} s")
    print(f"Average Inference FPS  : {avg_fps:.2f} FPS")
    if args.output:
        print(f"Output Saved To        : {Path(args.output).resolve()}")
    print("=" * 60)


if __name__ == "__main__":
    main()
