"""Evaluate YOLO object detector on VisDrone2019-DET (filtered to model classes).

Converts VisDrone2019-DET annotations on-the-fly into a temporary YOLO-format
dataset (symlinking images so no image data is duplicated), keeping ONLY the
VisDrone categories that exist in the target YOLO model, and runs Ultralytics
`model.val()` to compute standard Precision, Recall, mAP@0.5, mAP@0.5:0.95,
and inference latency/FPS.

Usage:
    .venv/bin/python scripts/eval_visdrone_det.py \
        --data-dir "/run/media/tutran27/New Volume/software_technology/VisDrone2019-DET/VisDrone2019-DET-test-dev" \
        --weights packages/cv-pipeline/models/best.pt
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Dict

from PIL import Image
from ultralytics import YOLO

# VisDrone2019-DET category IDs:
#   0: ignored regions, 1: pedestrian, 2: people, 3: bicycle,
#   4: car, 5: van, 6: truck, 7: tricycle, 8: awning-tricycle,
#   9: bus, 10: motor, 11: others
VISDRONE_TO_CANONICAL: Dict[int, str] = {
    4: "car",
    6: "truck",
    9: "bus",
    10: "motorbike",
}

# Aliases so the script works across model naming conventions (e.g. bike/motorcycle/motorbike)
MODEL_NAME_ALIASES: Dict[str, str] = {
    "car": "car",
    "truck": "truck",
    "bus": "bus",
    "motorbike": "motorbike",
    "motorcycle": "motorbike",
    "motor": "motorbike",
    "bike": "motorbike",
}


def build_visdrone_to_model_map(model_names: Dict[int, str], include_van: bool = False) -> Dict[int, int]:
    """Map VisDrone category IDs -> model class IDs for classes present in the model."""
    canonical_to_model_id: Dict[str, int] = {}
    for cls_id, raw_name in model_names.items():
        canon = MODEL_NAME_ALIASES.get(raw_name.strip().lower())
        if canon is not None and canon not in canonical_to_model_id:
            canonical_to_model_id[canon] = int(cls_id)

    mapping: Dict[int, int] = {}
    for vis_id, canon in VISDRONE_TO_CANONICAL.items():
        if canon in canonical_to_model_id:
            mapping[vis_id] = canonical_to_model_id[canon]

    if include_van and "car" in canonical_to_model_id:
        mapping[5] = canonical_to_model_id["car"]

    return mapping


def prepare_yolo_dataset(
    data_dir: Path,
    work_dir: Path,
    vis_to_model: Dict[int, int],
    model_names: Dict[int, str],
) -> tuple[Path, dict]:
    """Create YOLO-format dataset directory with symlinked images and filtered labels."""
    src_images = data_dir / "images"
    src_annots = data_dir / "annotations"
    if not src_images.is_dir() or not src_annots.is_dir():
        raise FileNotFoundError(f"Expected 'images/' and 'annotations/' inside {data_dir}")

    dst_images = work_dir / "images" / "val"
    dst_labels = work_dir / "labels" / "val"
    dst_images.mkdir(parents=True, exist_ok=True)
    dst_labels.mkdir(parents=True, exist_ok=True)

    stats = {
        "total_images": 0,
        "images_with_gt": 0,
        "total_boxes_kept": 0,
        "total_boxes_skipped": 0,
        "boxes_per_model_class": {int(k): 0 for k in model_names},
    }

    img_files = sorted(
        p for p in src_images.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"}
    )
    stats["total_images"] = len(img_files)

    for img_path in img_files:
        os.symlink(img_path.resolve(), dst_images / img_path.name)
        ann_path = src_annots / f"{img_path.stem}.txt"
        lbl_path = dst_labels / f"{img_path.stem}.txt"

        with Image.open(img_path) as im:
            img_w, img_h = im.size

        yolo_lines = []
        if ann_path.exists():
            for raw_line in ann_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                parts = line.split(",")
                if len(parts) < 6:
                    continue
                x, y, w, h = float(parts[0]), float(parts[1]), float(parts[2]), float(parts[3])
                score = int(float(parts[4]))
                cat = int(float(parts[5]))

                # Skip VisDrone ignored regions (score == 0 or cat == 0) and unmapped classes
                if score == 0 or cat not in vis_to_model or w <= 0 or h <= 0:
                    stats["total_boxes_skipped"] += 1
                    continue

                cls_id = vis_to_model[cat]
                xc = max(0.0, min(1.0, (x + w / 2.0) / img_w))
                yc = max(0.0, min(1.0, (y + h / 2.0) / img_h))
                wn = max(0.0, min(1.0, w / img_w))
                hn = max(0.0, min(1.0, h / img_h))
                if wn <= 0 or hn <= 0:
                    stats["total_boxes_skipped"] += 1
                    continue

                yolo_lines.append(f"{cls_id} {xc:.6f} {yc:.6f} {wn:.6f} {hn:.6f}")
                stats["total_boxes_kept"] += 1
                stats["boxes_per_model_class"][cls_id] += 1

        if yolo_lines:
            stats["images_with_gt"] += 1
        lbl_path.write_text("\n".join(yolo_lines), encoding="utf-8")

    # Write data.yaml
    yaml_lines = [
        f"path: {work_dir.resolve()}",
        "train: images/val",
        "val: images/val",
        "names:",
    ]
    for cls_id in sorted(model_names):
        yaml_lines.append(f"  {cls_id}: {model_names[cls_id]}")
    yaml_path = work_dir / "visdrone_eval.yaml"
    yaml_path.write_text("\n".join(yaml_lines) + "\n", encoding="utf-8")

    return yaml_path, stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate YOLO detector on VisDrone2019-DET.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("/run/media/tutran27/New Volume/software_technology/VisDrone2019-DET/VisDrone2019-DET-test-dev"),
        help="Path to VisDrone2019-DET split directory containing images/ and annotations/",
    )
    parser.add_argument(
        "--weights",
        type=Path,
        default=Path("packages/cv-pipeline/models/best.pt"),
        help="Path to YOLO .pt weights",
    )
    parser.add_argument("--imgsz", type=int, default=640, help="Inference image size")
    parser.add_argument("--batch", type=int, default=16, help="Validation batch size")
    parser.add_argument("--conf", type=float, default=0.001, help="Confidence threshold for mAP eval")
    parser.add_argument("--iou", type=float, default=0.6, help="NMS IoU threshold")
    parser.add_argument("--device", type=str, default="0", help="CUDA device or 'cpu'")
    parser.add_argument("--include-van", action="store_true", help="Also map VisDrone 'van' (5) to 'car'")
    parser.add_argument("--output-json", type=Path, default=None, help="Optional path to save JSON summary")
    args = parser.parse_args()

    model = YOLO(str(args.weights))
    model_names: Dict[int, str] = {int(k): str(v) for k, v in model.names.items()}
    vis_to_model = build_visdrone_to_model_map(model_names, include_van=args.include_van)
    eval_classes = sorted(set(vis_to_model.values()))

    print(f"Weights       : {args.weights}")
    print(f"Model classes : {model_names}")
    print(f"VisDrone map  : {vis_to_model} (eval classes: {[model_names[c] for c in eval_classes]})")

    work_dir = Path(tempfile.mkdtemp(prefix="visdrone_yolo_eval_"))
    try:
        yaml_path, stats = prepare_yolo_dataset(args.data_dir, work_dir, vis_to_model, model_names)
        print(
            f"Prepared {stats['total_images']} images "
            f"({stats['images_with_gt']} with GT), "
            f"kept {stats['total_boxes_kept']} boxes, "
            f"skipped {stats['total_boxes_skipped']} boxes."
        )
        print(
            "GT boxes per class:",
            {model_names[k]: v for k, v in stats["boxes_per_model_class"].items() if k in eval_classes},
        )

        metrics = model.val(
            data=str(yaml_path),
            split="val",
            imgsz=args.imgsz,
            batch=args.batch,
            conf=args.conf,
            iou=args.iou,
            device=args.device,
            classes=eval_classes,
            plots=False,
            save_json=False,
            verbose=True,
        )

        # Build structured summary
        per_class = {}
        ap_class_indices = list(metrics.box.ap_class_index)
        for idx, cls_id in enumerate(ap_class_indices):
            cls_id_int = int(cls_id)
            p_val, r_val, ap50_val, ap_val = metrics.box.class_result(idx)
            f1_val = (2 * p_val * r_val / (p_val + r_val)) if (p_val + r_val) > 0 else 0.0
            per_class[model_names[cls_id_int]] = {
                "gt_boxes": stats["boxes_per_model_class"].get(cls_id_int, 0),
                "precision": round(float(p_val), 4),
                "recall": round(float(r_val), 4),
                "f1": round(float(f1_val), 4),
                "mAP50": round(float(ap50_val), 4),
                "mAP50_95": round(float(ap_val), 4),
            }

        speed = {k: round(float(v), 2) for k, v in metrics.speed.items()}
        inf_ms = speed.get("inference", 0.0)
        total_ms = sum(speed.values())

        summary = {
            "weights": str(args.weights),
            "dataset": str(args.data_dir),
            "imgsz": args.imgsz,
            "include_van": args.include_van,
            "evaluated_classes": [model_names[c] for c in eval_classes],
            "dataset_stats": stats,
            "overall": {
                "precision": round(float(metrics.box.mp), 4),
                "recall": round(float(metrics.box.mr), 4),
                "mAP50": round(float(metrics.box.map50), 4),
                "mAP50_95": round(float(metrics.box.map), 4),
            },
            "per_class": per_class,
            "speed_ms_per_img": speed,
            "fps_inference_only": round(1000.0 / inf_ms, 1) if inf_ms > 0 else None,
            "fps_end_to_end": round(1000.0 / total_ms, 1) if total_ms > 0 else None,
        }

        print("\n=== EVALUATION SUMMARY (JSON) ===")
        print(json.dumps(summary, indent=2, ensure_ascii=False))

        if args.output_json is not None:
            args.output_json.parent.mkdir(parents=True, exist_ok=True)
            args.output_json.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
