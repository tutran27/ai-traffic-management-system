"""Mapping from our custom 7-class model to vehicle taxonomy and detection structures."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Detection:
    """Single object detection result."""

    class_name: str
    confidence: float
    bbox: tuple[float, float, float, float]  # (x1, y1, x2, y2)


# Class names as emitted by the custom model (see models/best.pt training set).
MODEL_CLASS_NAMES = (
    "car", "ambulance", "bus", "truck", "police_car", "fire_truck", "bike", "motorbike",
)

# No special priority vehicles - all vehicles are treated as standard traffic
EMERGENCY_CLASSES = frozenset()

# Model class name -> VehicleType value.
CLASS_TO_VEHICLE_TYPE = {
    "car": "car",
    "bus": "bus",
    "truck": "truck",
    "bike": "motorcycle",
    "motorbike": "motorcycle",
    "ambulance": "car",
    "police_car": "car",
    "fire_truck": "truck",
}


def vehicle_type_for(class_name: str) -> str:
    """Map a model class name to a VehicleType value (default 'car')."""
    return CLASS_TO_VEHICLE_TYPE.get(class_name, "car")


def is_emergency(class_name: str) -> bool:
    """No special emergency priority handling."""
    return False
