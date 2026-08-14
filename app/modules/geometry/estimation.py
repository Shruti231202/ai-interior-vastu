"""Single-image room geometry estimation.

Approach (pragmatic, CPU-only, documented as approximate):
  * floor mask   -> largest low-texture region in the lower part of the image
  * room frame   -> bounding box of the floor region (normalized 0..1)
  * footprints   -> each furniture contact point (bbox bottom-centre) is
                    normalized into the floor frame to give a top-down footprint
  * north vector -> user-declared compass rotation (0° = image-up is north)

A future stage can replace these heuristics with monocular depth (Depth
Anything) + homography without changing downstream contracts.
"""
from __future__ import annotations

import math
from pathlib import Path

import cv2
import numpy as np

from app.domain import FurnitureItem, RoomGeometry, Zone
from app.modules.vision.detector import Detection


def estimate_floor_mask(rgb: np.ndarray) -> np.ndarray:
    h, w = rgb.shape[:2]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    # seed colour from a low central point (assumed floor)
    seed_u, seed_v = int(w * 0.5), int(h * 0.9)
    seed = hsv[seed_v, seed_u].astype(np.float32)

    def near(px: np.ndarray, tol: float) -> np.ndarray:
        return np.abs(px.astype(np.float32) - seed).sum(axis=2) < tol

    # tolerance generous for floors; limit to lower 60% (floor plane)
    candidate = near(hsv, 60.0)
    lower = np.zeros_like(candidate)
    lower[int(h * 0.4) :, :] = True
    candidate &= lower

    mask = candidate.astype(np.uint8) * 255
    kernel = np.ones((11, 11), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=3)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=2)

    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if num_labels <= 1:
        return np.zeros_like(mask)
    # keep component containing the seed point
    best = 1
    for label in range(1, num_labels):
        if labels[seed_v, seed_u] == label:
            best = label
            break
    return (labels == best).astype(np.uint8) * 255


def _polygon_from_mask(mask: np.ndarray) -> list[list[float]]:
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return []
    cnt = max(contours, key=cv2.contourArea)
    if len(cnt) < 3:
        return []
    h, w = mask.shape[:2]
    return [[float(px) / w, float(py) / h] for px, py in cnt.reshape(-1, 2).tolist()]


def estimate_room_geometry(
    rgb: np.ndarray, floor_mask: np.ndarray, north_degrees: float
) -> RoomGeometry:
    h, w = rgb.shape[:2]
    ys, xs = np.where(floor_mask > 0)
    geometry = RoomGeometry(
        width_px=w,
        height_px=h,
        north_vector={"north_degrees": float(north_degrees % 360), "nx": math.sin(math.radians(north_degrees)), "ny": -math.cos(math.radians(north_degrees))},
    )
    if xs.size == 0:
        geometry.room_polygon = [[0, 0], [1, 0], [1, 1], [0, 1]]
        geometry.confidence = 0.0
    else:
        geometry.room_polygon = _polygon_from_mask(floor_mask)
        covered = float(floor_mask.sum() / (h * w))
        geometry.confidence = min(1.0, covered * 3.0)
    geometry.floor_mask_path = ""
    geometry.depth_map_path = ""
    geometry.zones = build_zones(float(north_degrees % 360))
    return geometry


def build_zones(north_degrees: float) -> list[Zone]:
    """8 compass zones + centre, in a 3x3 cell grid, rotated by north."""
    names = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    base = [  # order around the compass, cell centres (x right, y down) in 3x3
        (0.5, 0.125, "N"),
        (0.875, 0.125, "NE"),
        (0.875, 0.5, "E"),
        (0.875, 0.875, "SE"),
        (0.5, 0.875, "S"),
        (0.125, 0.875, "SW"),
        (0.125, 0.5, "W"),
        (0.125, 0.125, "NW"),
    ]
    # image-up = north at 0°. A positive north_degrees rotates north clockwise.
    steps = int(round(north_degrees / 45.0)) % 8
    zones: list[Zone] = []
    for i, (cx, cy, name) in enumerate(base):
        idx = (i + steps) % 8
        nx, ny, _ = base[idx]
        zones.append(Zone(name=name, cx=nx, cy=ny, radius=0.25))
    zones.append(Zone(name="CENTER", cx=0.5, cy=0.5, radius=0.22))
    return zones


def zone_of(point: tuple[float, float], zones: list[Zone]) -> str:
    """Return compass zone name containing the normalized point."""
    x, y = point
    for zone in zones:
        if zone.name == "CENTER":
            continue
        if abs(x - zone.cx) < zone.radius and abs(y - zone.cy) < zone.radius:
            return zone.name
    # fall back to nearest octant via angle
    dx, dy = x - 0.5, y - 0.5
    if dx * dx + dy * dy <= 0.05:
        return "CENTER"
    angle = math.degrees(math.atan2(dx, -dy)) % 360  # 0=north, clockwise
    names = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    return names[int(round(angle / 45.0)) % 8]


def project_footprints(
    rgb: np.ndarray, floor_mask: np.ndarray, detections: list[Detection]
) -> list[dict]:
    """Map each detection to a normalized top-down footprint dict."""
    h, w = rgb.shape[:2]
    ys, xs = np.where(floor_mask > 0)
    if xs.size == 0:
        bx0, by0, bx1, by1 = 0, 0, w - 1, h - 1
    else:
        bx0, by0, bx1, by1 = xs.min(), ys.min(), xs.max(), ys.max()
    bw, bh = max(bx1 - bx0, 1), max(by1 - by0, 1)

    footprints = []
    for det in detections:
        x1, y1, x2, y2 = det.bbox_xyxy
        cx = (x1 + x2) / 2.0  # horizontal centre at floor level
        contact_y = min(y2, h - 1)  # bottom of box ~ where it meets the floor
        fw = max((x2 - x1) / bw, 0.04)
        fh = max((y2 - y1) / bh, 0.04)
        px = (cx - bx0) / bw
        py = (contact_y - by0) / bh
        px = float(np.clip(px, 0.02, 0.98))
        py = float(np.clip(py, 0.02, 0.98))
        footprints.append(
            {
                "x": max(0.0, px - fw / 2),
                "y": max(0.0, py - fh / 2),
                "w": min(fw, 0.95),
                "h": min(fh, 0.95),
            }
        )
    return footprints
