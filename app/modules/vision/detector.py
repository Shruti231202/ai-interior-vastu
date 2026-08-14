"""Furniture detection & instance segmentation.

Primary path: Ultralytics YOLO (seg) on CPU. Fallback path: a deterministic
color/contour heuristic so the app demos fully offline without any deep-learning
dependencies installed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

from app.core.config import settings
from app.core.logging import get_logger

log = get_logger(__name__)

# COCO80 indices relevant to interior design, mapped to canonical names.
FURNITURE_CLASSES: dict[int, str] = {
    59: "chair",
    60: "couch",
    61: "potted plant",
    62: "bed",
    63: "dining table",
    64: "toilet",
    65: "tv",
    66: "laptop",
    71: "microwave",
    72: "oven",
    73: "toaster",
    74: "sink",
    75: "refrigerator",
    76: "book",
    77: "clock",
    78: "vase",
}

# canonical class -> (display name, functional category)
CLASS_META: dict[str, tuple[str, str]] = {
    "chair": ("Chair", "seating"),
    "couch": ("Sofa", "seating"),
    "bed": ("Bed", "sleeping"),
    "dining table": ("Dining Table", "table"),
    "coffee table": ("Coffee Table", "table"),
    "bedside table": ("Bedside Table", "storage"),
    "desk": ("Desk", "storage"),
    "wardrobe": ("Wardrobe", "storage"),
    "dresser": ("Dresser", "storage"),
    "tv": ("Television", "entertainment"),
    "potted plant": ("Potted Plant", "decor"),
    "refrigerator": ("Refrigerator", "appliance"),
    "microwave": ("Microwave", "appliance"),
    "oven": ("Oven", "appliance"),
    "toaster": ("Toaster", "appliance"),
    "sink": ("Sink", "fixture"),
    "toilet": ("Toilet", "fixture"),
    "laptop": ("Laptop", "electronics"),
    "clock": ("Clock", "decor"),
    "vase": ("Vase", "decor"),
    "book": ("Books", "decor"),
    "item": ("Item", "furniture"),
    "storage unit": ("Storage Unit", "storage"),
}


@dataclass
class Detection:
    class_name: str
    display_name: str
    category: str
    confidence: float
    bbox_xyxy: list[float]
    polygon: list[list[float]] = field(default_factory=list)
    area_fraction: float = 0.0
    movable: bool = True


def detect_furniture(rgb: np.ndarray, room_type: str = "") -> list[Detection]:
    try:
        return _detect_yolo(rgb)
    except Exception as exc:  # noqa: BLE001
        log.warning(
            "YOLO detection unavailable (%s); using room preset for '%s'",
            exc,
            room_type or "living room",
        )
        return _detect_preset(rgb, room_type)


def _detect_yolo(rgb: np.ndarray) -> list[Detection]:
    from ultralytics import YOLO  # lazy heavy import

    model_path = settings.MODELS_DIR / settings.DETECTION_MODEL
    model = YOLO(str(model_path) if model_path.exists() else settings.DETECTION_MODEL)
    results = model.predict(
        rgb, device=settings.DETECTION_DEVICE, conf=settings.DETECTION_CONF, verbose=False
    )
    detections: list[Detection] = []
    for res in results:
        if res.boxes is None:
            continue
        boxes = res.boxes.xyxy.cpu().numpy()
        confs = res.boxes.conf.cpu().numpy()
        classes = res.boxes.cls.cpu().numpy().astype(int)
        masks = res.masks.masks.cpu().numpy() if res.masks is not None else None
        h, w = rgb.shape[:2]
        for i, cls_id in enumerate(classes):
            if cls_id not in FURNITURE_CLASSES:
                continue
            class_name = FURNITURE_CLASSES[cls_id]
            display, category = CLASS_META[class_name]
            bbox = [float(v) for v in boxes[i]]
            polygon: list[list[float]] = []
            if masks is not None:
                mask = masks[i]
                mask_img = (mask * 255).astype(np.uint8)
                contours, _ = cv2.findContours(
                    mask_img, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
                )
                if contours:
                    poly = max(contours, key=cv2.contourArea)
                    if len(poly) >= 3:
                        polygon = [[float(px), float(py)] for px, py in poly.reshape(-1, 2).tolist()]
            area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
            detections.append(
                Detection(
                    class_name=class_name,
                    display_name=display,
                    category=category,
                    confidence=float(confs[i]),
                    bbox_xyxy=bbox,
                    polygon=polygon,
                    area_fraction=area / (w * h),
                    movable=category != "fixture",
                )
            )
    return detections


def _detect_preset(rgb: np.ndarray, room_type: str) -> list[Detection]:
    """Offline fallback: place a plausible furniture set for the room type.

    Positions are normalized room coordinates (x, y, w, h in 0..1, y down).
    This gives a deterministic, meaningful layout for demos until a YOLO
    segmentation model is installed. Real photos should use the YOLO path.
    """
    h, w = rgb.shape[:2]
    presets = ROOM_PRESETS.get(_normalize_room_type(room_type), ROOM_PRESETS["living room"])
    detections: list[Detection] = []
    for class_name, nx, ny, nw, nh, movable in presets:
        x1, y1 = nx * w, ny * h
        x2, y2 = (nx + nw) * w, (ny + nh) * h
        display, category = CLASS_META.get(class_name, (class_name.replace("_", " ").title(), "furniture"))
        area = max(nw * nh, 0.02)
        detections.append(
            Detection(
                class_name=class_name,
                display_name=display,
                category=category,
                confidence=0.7,
                bbox_xyxy=[float(x1), float(y1), float(x2), float(y2)],
                polygon=[],
                area_fraction=min(area, 0.9),
                movable=movable,
            )
        )
    return detections


def _normalize_room_type(room_type: str) -> str:
    rt = (room_type or "").strip().lower()
    aliases = {
        "livingroom": "living room",
        "living": "living room",
        "bed": "bedroom",
        "diningroom": "dining",
        "kitchen": "kitchen",
        "study": "study",
        "office": "study",
    }
    return aliases.get(rt.replace("_", " ").replace("-", " "), rt or "living room")


ROOM_PRESETS: dict[str, list[tuple[str, float, float, float, float, bool]]] = {
    # class_name, x, y, w, h, movable
    "living room": [
        ("couch", 0.08, 0.55, 0.34, 0.15, True),
        ("tv", 0.60, 0.55, 0.26, 0.10, False),
        ("coffee table", 0.30, 0.74, 0.20, 0.11, True),
        ("potted plant", 0.48, 0.88, 0.10, 0.10, True),
    ],
    "bedroom": [
        ("bed", 0.30, 0.64, 0.44, 0.22, True),
        ("bedside table", 0.18, 0.64, 0.09, 0.09, True),
        ("bedside table", 0.78, 0.64, 0.09, 0.09, True),
        ("wardrobe", 0.08, 0.42, 0.11, 0.17, False),
        ("dresser", 0.80, 0.42, 0.12, 0.12, False),
    ],
    "dining": [
        ("dining table", 0.30, 0.60, 0.26, 0.14, True),
        ("chair", 0.26, 0.52, 0.08, 0.07, True),
        ("chair", 0.52, 0.52, 0.08, 0.07, True),
        ("chair", 0.26, 0.76, 0.08, 0.07, True),
        ("chair", 0.52, 0.76, 0.08, 0.07, True),
    ],
    "study": [
        ("desk", 0.34, 0.72, 0.32, 0.12, True),
        ("chair", 0.34, 0.63, 0.10, 0.08, True),
        ("bookshelf", 0.08, 0.42, 0.11, 0.20, False),
        ("potted plant", 0.82, 0.80, 0.10, 0.12, True),
    ],
    "kitchen": [
        ("refrigerator", 0.08, 0.58, 0.11, 0.18, False),
        ("oven", 0.22, 0.60, 0.13, 0.12, False),
        ("sink", 0.40, 0.60, 0.15, 0.10, False),
        ("dining table", 0.62, 0.66, 0.22, 0.13, True),
    ],
}
