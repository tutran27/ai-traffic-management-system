"""Download a lightweight multi-camera test subset of UA-DETRAC from Hugging Face
(via HTTP Range requests — ~80 MB instead of 4.25 GB) and evaluate YOLO vehicle
detection performance (class-agnostic 'vehicle' with UA-DETRAC ignored-region handling).

Usage:
    .venv/bin/python scripts/eval_ua_detrac_hf.py \
        --weights packages/cv-pipeline/models/best.pt \
        --num-seqs 10 --frames-per-seq 100
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import struct
import time
import urllib.request
import zipfile
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import requests
from ultralytics import YOLO

HF_TEST_ZIP_URL = (
    "https://huggingface.co/datasets/abhineet123/ua_detrac/resolve/main/ua_detrac_test_set.zip"
)


class HttpRangeFile:
    """Minimal seekable file-like object over HTTP Range requests for zipfile."""

    def __init__(self, url: str) -> None:
        req = urllib.request.Request(url, method="HEAD")
        with urllib.request.urlopen(req, timeout=30) as r:
            self.url = r.geturl()
            self.size = int(r.headers["Content-Length"])
        self.pos = 0

    def seekable(self) -> bool:
        return True

    def readable(self) -> bool:
        return True

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        if whence == io.SEEK_SET:
            self.pos = offset
        elif whence == io.SEEK_CUR:
            self.pos += offset
        elif whence == io.SEEK_END:
            self.pos = self.size + offset
        return self.pos

    def tell(self) -> int:
        return self.pos

    def read(self, n: int = -1) -> bytes:
        if n == 0 or self.pos >= self.size:
            return b""
        end = self.size - 1 if n < 0 else min(self.size - 1, self.pos + n - 1)
        req = urllib.request.Request(self.url, headers={"Range": f"bytes={self.pos}-{end}"})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
        self.pos += len(data)
        return data


def _fetch_zip_member(session: requests.Session, resolved_url: str, info: zipfile.ZipInfo) -> bytes:
    """Fetch a single ZIP member directly via one keep-alive HTTP Range request."""
    # Read local header (30 bytes) + filename + extra (generous 256 bytes margin) + compressed data
    start = info.header_offset
    end = start + 30 + len(info.filename.encode("utf-8")) + 256 + info.compress_size
    r = session.get(resolved_url, headers={"Range": f"bytes={start}-{end}"}, timeout=60)
    r.raise_for_status()
    buf = r.content
    if buf[:4] != b"PK\x03\x04":
        raise RuntimeError(f"Invalid local ZIP header for {info.filename}")
    fname_len, extra_len = struct.unpack("<HH", buf[26:30])
    data_start = 30 + fname_len + extra_len
    comp_data = buf[data_start : data_start + info.compress_size]
    if info.compress_type == zipfile.ZIP_STORED:
        return comp_data
    elif info.compress_type == zipfile.ZIP_DEFLATED:
        return zlib.decompress(comp_data, -15)
    raise RuntimeError(f"Unsupported ZIP compression type {info.compress_type}")


def download_subset(
    out_dir: Path,
    num_seqs: int = 10,
    frames_per_seq: int = 100,
) -> Tuple[List[Path], Dict[str, dict]]:
    """Extract evenly-spaced frames from `num_seqs` distinct UA-DETRAC test cameras."""
    out_dir.mkdir(parents=True, exist_ok=True)
    meta_path = out_dir / "subset_manifest.json"

    if meta_path.exists():
        manifest = json.loads(meta_path.read_text(encoding="utf-8"))
        if (
            manifest.get("num_seqs") == num_seqs
            and manifest.get("frames_per_seq") == frames_per_seq
        ):
            img_paths = [Path(p) for p in manifest["images"]]
            if all(p.exists() for p in img_paths):
                print(f"Using cached UA-DETRAC subset at {out_dir} ({len(img_paths)} images)")
                return img_paths, manifest["annotations"]

    print(f"Opening remote zip index: {HF_TEST_ZIP_URL}")
    t0 = time.perf_counter()
    range_file = HttpRangeFile(HF_TEST_ZIP_URL)
    resolved_url = range_file.url

    with zipfile.ZipFile(range_file) as zf:
        all_names = zf.namelist()
        seq_csvs = sorted(n for n in all_names if n.endswith("/annotations.csv"))
        indices = np.linspace(0, len(seq_csvs) - 1, num=min(num_seqs, len(seq_csvs)), dtype=int)
        chosen_seqs = [seq_csvs[i].split("/")[0] for i in indices]
        print(f"Selected {len(chosen_seqs)} camera sequences: {chosen_seqs}")

        img_by_seq: Dict[str, List[str]] = defaultdict(list)
        for name in all_names:
            if name.endswith(".jpg"):
                seq = name.split("/")[0]
                if seq in chosen_seqs:
                    img_by_seq[seq].append(name)

        img_paths: List[Path] = []
        annotations: Dict[str, dict] = {}
        download_tasks: List[Tuple[zipfile.ZipInfo, Path]] = []

        session = requests.Session()
        adapter = requests.adapters.HTTPAdapter(pool_connections=16, pool_maxsize=16)
        session.mount("https://", adapter)
        session.mount("http://", adapter)

        bytes_downloaded = 0
        for seq in chosen_seqs:
            seq_dir = out_dir / seq
            seq_dir.mkdir(parents=True, exist_ok=True)

            csv_dst = seq_dir / "annotations.csv"
            if csv_dst.exists():
                csv_bytes = csv_dst.read_bytes()
            else:
                csv_bytes = _fetch_zip_member(session, resolved_url, zf.getinfo(f"{seq}/annotations.csv"))
                bytes_downloaded += len(csv_bytes)
                csv_dst.write_bytes(csv_bytes)

            gt_by_file: Dict[str, List[List[float]]] = defaultdict(list)
            ign_by_file: Dict[str, List[List[float]]] = defaultdict(list)
            reader = csv.DictReader(io.StringIO(csv_bytes.decode("utf-8")))
            for row in reader:
                fname = row["filename"].strip()
                cls_name = row["class"].strip().lower()
                box = [
                    float(row["xmin"]),
                    float(row["ymin"]),
                    float(row["xmax"]),
                    float(row["ymax"]),
                ]
                if cls_name == "ignored":
                    ign_by_file[fname].append(box)
                elif cls_name == "vehicle":
                    gt_by_file[fname].append(box)

            seq_imgs = sorted(img_by_seq[seq])
            f_idx = np.linspace(0, len(seq_imgs) - 1, num=min(frames_per_seq, len(seq_imgs)), dtype=int)
            for idx in f_idx:
                member = seq_imgs[idx]
                fname = member.split("/")[-1]
                dst = seq_dir / fname
                img_paths.append(dst)
                annotations[str(dst)] = {
                    "gt": gt_by_file.get(fname, []),
                    "ignored": ign_by_file.get(fname, []),
                }
                if not dst.exists():
                    download_tasks.append((zf.getinfo(member), dst))

        if download_tasks:
            print(f"Downloading {len(download_tasks)} remaining frames in parallel (16 threads)...")
            def _worker(item: Tuple[zipfile.ZipInfo, Path]) -> int:
                info, dst = item
                data = _fetch_zip_member(session, resolved_url, info)
                dst.write_bytes(data)
                return len(data)

            with ThreadPoolExecutor(max_workers=16) as ex:
                futs = [ex.submit(_worker, item) for item in download_tasks]
                for fut in as_completed(futs):
                    bytes_downloaded += fut.result()

    elapsed = time.perf_counter() - t0
    print(
        f"Prepared {len(img_paths)} frames ({bytes_downloaded / (1024 * 1024):.1f} MB downloaded) "
        f"in {elapsed:.1f}s -> {out_dir}"
    )

    manifest = {
        "num_seqs": num_seqs,
        "frames_per_seq": frames_per_seq,
        "sequences": chosen_seqs,
        "images": [str(p) for p in img_paths],
        "annotations": annotations,
    }
    meta_path.write_text(json.dumps(manifest), encoding="utf-8")
    return img_paths, annotations


def box_iou_matrix(boxes1: np.ndarray, boxes2: np.ndarray) -> np.ndarray:
    if len(boxes1) == 0 or len(boxes2) == 0:
        return np.zeros((len(boxes1), len(boxes2)), dtype=np.float32)
    x1 = np.maximum(boxes1[:, None, 0], boxes2[None, :, 0])
    y1 = np.maximum(boxes1[:, None, 1], boxes2[None, :, 1])
    x2 = np.minimum(boxes1[:, None, 2], boxes2[None, :, 2])
    y2 = np.minimum(boxes1[:, None, 3], boxes2[None, :, 3])
    inter = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
    area1 = np.maximum(0.0, boxes1[:, 2] - boxes1[:, 0]) * np.maximum(0.0, boxes1[:, 3] - boxes1[:, 1])
    area2 = np.maximum(0.0, boxes2[:, 2] - boxes2[:, 0]) * np.maximum(0.0, boxes2[:, 3] - boxes2[:, 1])
    union = area1[:, None] + area2[None, :] - inter
    return np.where(union > 0, inter / union, 0.0)


def box_ioa_matrix(preds: np.ndarray, ignored: np.ndarray) -> np.ndarray:
    """Intersection over prediction area (for UA-DETRAC ignored-region filtering)."""
    if len(preds) == 0 or len(ignored) == 0:
        return np.zeros((len(preds), len(ignored)), dtype=np.float32)
    x1 = np.maximum(preds[:, None, 0], ignored[None, :, 0])
    y1 = np.maximum(preds[:, None, 1], ignored[None, :, 1])
    x2 = np.minimum(preds[:, None, 2], ignored[None, :, 2])
    y2 = np.minimum(preds[:, None, 3], ignored[None, :, 3])
    inter = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
    pred_area = np.maximum(0.0, preds[:, 2] - preds[:, 0]) * np.maximum(0.0, preds[:, 3] - preds[:, 1])
    return np.where(pred_area[:, None] > 0, inter / pred_area[:, None], 0.0)


def compute_ap_101(recalls: np.ndarray, precisions: np.ndarray) -> float:
    """COCO 101-point interpolated AP."""
    mrec = np.concatenate(([0.0], recalls, [1.0]))
    mpre = np.concatenate(([1.0], precisions, [0.0]))
    mpre = np.flip(np.maximum.accumulate(np.flip(mpre)))
    x = np.linspace(0.0, 1.0, 101)
    return float(np.trapezoid(np.interp(x, mrec, mpre), x))


def evaluate_predictions(
    all_preds: Dict[str, np.ndarray],
    annotations: Dict[str, dict],
    iou_thresholds: np.ndarray,
) -> dict:
    """Compute COCO-style AP@0.5, AP@0.5:0.95, and Precision/Recall/F1 at conf=0.25."""
    total_gt = sum(len(v["gt"]) for v in annotations.values())
    if total_gt == 0:
        raise RuntimeError("No ground-truth boxes found!")

    # Per IoU threshold, collect (conf, tp_flag) across all images
    confs_all: List[float] = []
    tp_matrix_rows: List[np.ndarray] = []

    for img_key, ann in annotations.items():
        gt = np.array(ann["gt"], dtype=np.float32).reshape(-1, 4)
        ign = np.array(ann["ignored"], dtype=np.float32).reshape(-1, 4)
        preds = all_preds.get(img_key, np.zeros((0, 5), dtype=np.float32))
        if len(preds) == 0:
            continue

        # Sort predictions by confidence descending
        order = np.argsort(-preds[:, 4])
        preds = preds[order]
        pred_boxes = preds[:, :4]
        pred_confs = preds[:, 4]

        iou_mat = box_iou_matrix(pred_boxes, gt)
        ioa_ign = box_ioa_matrix(pred_boxes, ign)
        in_ignored = (ioa_ign.max(axis=1) > 0.5) if len(ign) > 0 else np.zeros(len(preds), dtype=bool)

        matched_gt = np.zeros((len(iou_thresholds), len(gt)), dtype=bool)

        for p_idx in range(len(preds)):
            tp_row = np.zeros(len(iou_thresholds), dtype=bool)
            matched_any_50 = False
            if len(gt) > 0:
                best_gt = int(np.argmax(iou_mat[p_idx]))
                best_iou = float(iou_mat[p_idx, best_gt])
                for t_idx, thr in enumerate(iou_thresholds):
                    if best_iou >= thr and not matched_gt[t_idx, best_gt]:
                        matched_gt[t_idx, best_gt] = True
                        tp_row[t_idx] = True
                        if t_idx == 0:
                            matched_any_50 = True

            # UA-DETRAC protocol: unmatched predictions inside ignored regions are NOT penalized
            if not matched_any_50 and in_ignored[p_idx]:
                continue

            confs_all.append(float(pred_confs[p_idx]))
            tp_matrix_rows.append(tp_row)

    if not confs_all:
        return {"total_gt": total_gt, "AP50": 0.0, "AP50_95": 0.0}

    confs = np.array(confs_all, dtype=np.float32)
    tp_mat = np.stack(tp_matrix_rows, axis=0)  # (N_preds, N_ious)
    order = np.argsort(-confs)
    confs = confs[order]
    tp_mat = tp_mat[order]

    aps = []
    for t_idx in range(len(iou_thresholds)):
        tp_cum = np.cumsum(tp_mat[:, t_idx].astype(np.float64))
        fp_cum = np.cumsum((~tp_mat[:, t_idx]).astype(np.float64))
        rec = tp_cum / total_gt
        prec = tp_cum / np.maximum(tp_cum + fp_cum, 1e-9)
        aps.append(compute_ap_101(rec, prec))

    # Metrics at conf >= 0.25 (IoU=0.5) and best F1 (IoU=0.5)
    tp50 = tp_mat[:, 0]
    tp_cum = np.cumsum(tp50.astype(np.float64))
    fp_cum = np.cumsum((~tp50).astype(np.float64))
    rec_curve = tp_cum / total_gt
    prec_curve = tp_cum / np.maximum(tp_cum + fp_cum, 1e-9)
    f1_curve = 2 * prec_curve * rec_curve / np.maximum(prec_curve + rec_curve, 1e-9)
    best_idx = int(np.argmax(f1_curve))

    mask_25 = confs >= 0.25
    if np.any(mask_25):
        tp25 = float(tp50[mask_25].sum())
        fp25 = float((~tp50[mask_25]).sum())
        p25 = tp25 / max(tp25 + fp25, 1e-9)
        r25 = tp25 / total_gt
        f1_25 = 2 * p25 * r25 / max(p25 + r25, 1e-9)
    else:
        p25 = r25 = f1_25 = 0.0

    return {
        "total_gt_vehicles": int(total_gt),
        "total_eval_predictions": int(len(confs)),
        "AP50": round(aps[0], 4),
        "AP50_95": round(float(np.mean(aps)), 4),
        "at_conf_0_25": {
            "precision": round(p25, 4),
            "recall": round(r25, 4),
            "f1": round(f1_25, 4),
        },
        "at_best_f1": {
            "conf_threshold": round(float(confs[best_idx]), 4),
            "precision": round(float(prec_curve[best_idx]), 4),
            "recall": round(float(rec_curve[best_idx]), 4),
            "f1": round(float(f1_curve[best_idx]), 4),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate YOLO on UA-DETRAC HF test subset.")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("/run/media/tutran27/New Volume/software_technology/ua_detrac_hf_test_subset"),
    )
    parser.add_argument("--weights", type=Path, default=Path("packages/cv-pipeline/models/best.pt"))
    parser.add_argument("--num-seqs", type=int, default=10)
    parser.add_argument("--frames-per-seq", type=int, default=100)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--device", type=str, default="0")
    args = parser.parse_args()

    img_paths, annotations = download_subset(
        args.out_dir, num_seqs=args.num_seqs, frames_per_seq=args.frames_per_seq
    )

    model = YOLO(str(args.weights))
    model_names = {int(k): str(v) for k, v in model.names.items()}
    print(f"Running {args.weights} ({model_names}) on {len(img_paths)} CCTV frames...")

    all_preds: Dict[str, np.ndarray] = {}
    pred_class_counts = Counter()
    speed_totals = defaultdict(float)

    t0 = time.perf_counter()
    for start in range(0, len(img_paths), args.batch):
        batch_paths = img_paths[start : start + args.batch]
        results = model.predict(
            source=[str(p) for p in batch_paths],
            imgsz=args.imgsz,
            conf=0.001,
            iou=0.6,
            device=args.device,
            verbose=False,
        )
        for p, res in zip(batch_paths, results):
            for k, v in res.speed.items():
                speed_totals[k] += float(v)
            boxes = res.boxes
            if boxes is not None and len(boxes) > 0:
                xyxy = boxes.xyxy.cpu().numpy()
                conf = boxes.conf.cpu().numpy()[:, None]
                cls_ids = boxes.cls.cpu().numpy().astype(int)
                all_preds[str(p)] = np.hstack([xyxy, conf]).astype(np.float32)
                for cid, cval in zip(cls_ids, conf[:, 0]):
                    if cval >= 0.25:
                        pred_class_counts[model_names.get(int(cid), str(cid))] += 1
            else:
                all_preds[str(p)] = np.zeros((0, 5), dtype=np.float32)

    wall_s = time.perf_counter() - t0
    n_imgs = len(img_paths)
    avg_speed = {k: round(v / n_imgs, 2) for k, v in speed_totals.items()}
    inf_ms = avg_speed.get("inference", 0.0)
    tot_ms = sum(avg_speed.values())

    iou_thresholds = np.linspace(0.5, 0.95, 10)
    metrics = evaluate_predictions(all_preds, annotations, iou_thresholds)

    summary = {
        "weights": str(args.weights),
        "model_classes": model_names,
        "dataset": f"abhineet123/ua_detrac (test subset: {args.num_seqs} cameras x {args.frames_per_seq} frames = {n_imgs} images)",
        "imgsz": args.imgsz,
        "metrics_vehicle_class_agnostic": metrics,
        "predicted_class_distribution_conf_0_25": dict(pred_class_counts),
        "speed_ms_per_img": avg_speed,
        "fps_inference_only": round(1000.0 / inf_ms, 1) if inf_ms > 0 else None,
        "fps_end_to_end": round(1000.0 / tot_ms, 1) if tot_ms > 0 else None,
        "wall_time_s": round(wall_s, 2),
    }

    print("\n=== UA-DETRAC HF EVALUATION SUMMARY ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
