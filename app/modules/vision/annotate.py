"""Draw detection overlays onto images."""
from __future__ import annotations

import cv2
import numpy as np

from app.modules.vision.detector import Detection

_PALETTE = [
    (255, 99, 71),
    (64, 224, 208),
    (255, 215, 0),
    (50, 205, 50),
    (255, 105, 180),
    (135, 206, 250),
    (255, 140, 0),
    (147, 112, 219),
]


def draw_detections(rgb: np.ndarray, detections: list[Detection]) -> np.ndarray:
    out = rgb.copy()
    for i, det in enumerate(detections):
        color = _PALETTE[i % len(_PALETTE)]
        if det.polygon:
            pts = np.array(det.polygon, dtype=np.int32).reshape(-1, 1, 2)
            cv2.polylines(out, [pts], True, color, 2)
            cv2.fillPoly(out, [pts], (color[0], color[1], color[2]))
            overlay = out
            mask_img = np.zeros(out.shape[:2], np.uint8)
            cv2.fillPoly(mask_img, [pts], 255)
            region = out[mask_img > 0]
            if region.size:
                tint = (region * 0.25 + np.array(color, dtype=np.uint8) * 0.75).astype(np.uint8)
                out[mask_img > 0] = tint
            _ = overlay
        x1, y1, x2, y2 = (int(v) for v in det.bbox_xyxy)
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
        label = f"{det.display_name} {det.confidence:.0%}"
        (tw, th), baseline = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
        ty = max(y1 - th - 6, 0)
        cv2.rectangle(out, (x1, ty), (x1 + tw, ty + th + baseline), color, -1)
        cv2.putText(
            out, label, (x1, ty + th + 2), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 2
        )
    return out
