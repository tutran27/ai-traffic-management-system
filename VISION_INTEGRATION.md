# Computer Vision Integration — YOLOv11 Perception Pipeline

This module integrates a custom **YOLOv11** vehicle-detection and tracking pipeline for real-time traffic monitoring and adaptive control:
- Multi-class vehicle detection and classification (`car`, `bus`, `truck`, `motorcycle`)
- Real-time vehicle speed estimation via camera homography
- Lane-level queue length measurement and stationary vehicle identification
- Red-light stop-line violation monitoring

---

## 1. Prerequisites & Models

- Python 3.9+ with `torch`, `torchvision`, `ultralytics`, and `opencv-python`
- NVIDIA GPU recommended for real-time inference (CPU fallback supported)
- Fine-tuned model weights bundled at `packages/cv-pipeline/models/best.pt`

## 2. Installation

Install required computer vision packages in your environment:

```bash
pip install -e packages/cv-pipeline
pip install ultralytics torch opencv-python
```

## 3. Pipeline Architecture

1. **Detection & Classification:**
   `YoloV11Detector` wraps YOLOv11 to detect traffic actors.
2. **Multi-Object Tracking:**
   ByteTrack tracks vehicle trajectories frame-to-frame, assigning unique track IDs.
3. **Speed & Homography:**
   `ApproachAnalyzer` projects 2D image coordinates onto the real-world road plane via homography matrix `H` to estimate real-world vehicle speed (m/s and km/h).
4. **Queue & Violation Analytics:**
   Lanes and stop-line regions are evaluated per frame. Vehicles below the stationary threshold are counted into queue lengths; vehicles crossing stop lines on red trigger violation logs.
5. **Adaptive Signal Feedback:**
   Estimated approach queues feed directly into the adaptive policy engine (`adaptive-policy`) for real-time signal timing adjustments.
