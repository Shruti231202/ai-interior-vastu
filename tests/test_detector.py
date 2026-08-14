"""Unit tests for offline furniture detection (room-type presets)."""
from __future__ import annotations

import numpy as np

from app.modules.vision.detector import detect_furniture


def _image(h: int = 400, w: int = 600) -> np.ndarray:
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[:, :, 0] = 180
    img[:, :, 1] = 175
    img[:, :, 2] = 160
    return img


def test_bedroom_preset_has_expected_furniture():
    dets = detect_furniture(_image(), room_type="bedroom")
    classes = [d.class_name for d in dets]
    assert "bed" in classes
    assert "wardrobe" in classes
    assert classes.count("bedside table") == 2
    assert all(d.display_name for d in dets)


def test_living_room_preset_has_couch_and_tv():
    dets = detect_furniture(_image(), room_type="living room")
    classes = [d.class_name for d in dets]
    assert "couch" in classes
    assert "tv" in classes
    assert "coffee table" in classes


def test_no_detection_covers_most_of_the_room():
    for room in ("bedroom", "living room", "dining", "study", "kitchen"):
        dets = detect_furniture(_image(), room_type=room)
        assert dets, f"preset for {room} produced no detections"
        assert all(d.area_fraction <= 0.85 for d in dets), f"giant blob in {room}"


def test_bboxes_inside_image():
    dets = detect_furniture(_image(), room_type="bedroom")
    h, w = 400, 600
    for d in dets:
        x1, y1, x2, y2 = d.bbox_xyxy
        assert 0 <= x1 < x2 <= w
        assert 0 <= y1 < y2 <= h


def test_fixtures_are_not_movable():
    dets = detect_furniture(_image(), room_type="kitchen")
    fixed = {d.class_name for d in dets if not d.movable}
    assert {"refrigerator", "sink"}.issubset(fixed)


def test_default_and_unknown_room_fall_back_to_living_room():
    default = {d.class_name for d in detect_furniture(_image(), room_type="")}
    unknown = {d.class_name for d in detect_furniture(_image(), room_type="gym")}
    assert "couch" in default
    assert "couch" in unknown
