"""Unit tests for the NSGA-II style layout optimizer."""
from __future__ import annotations

from app.domain import FurnitureItem, Intent, RoomGeometry, RoomLayout, VastuStrictness, Zone
from app.modules.constraints.model import build_problem_spec
from app.modules.optimizer.engine import LayoutOptimizer


def _room() -> RoomLayout:
    zones = [
        Zone(name="NE", cx=0.2, cy=0.2, radius=0.2),
        Zone(name="SE", cx=0.8, cy=0.2, radius=0.2),
        Zone(name="SW", cx=0.8, cy=0.8, radius=0.2),
        Zone(name="NW", cx=0.2, cy=0.8, radius=0.2),
        Zone(name="CENTER", cx=0.5, cy=0.5, radius=0.2),
    ]
    furniture = [
        FurnitureItem(id="1", class_name="bed", width=0.3, height=0.2, x=0.1, y=0.6, movable=True, confidence=0.9),
        FurnitureItem(id="2", class_name="wardrobe", width=0.2, height=0.15, x=0.75, y=0.7, movable=True, confidence=0.8),
        FurnitureItem(id="3", class_name="chair", width=0.15, height=0.15, x=0.4, y=0.3, movable=True, confidence=0.7),
    ]
    return RoomLayout(
        geometry=RoomGeometry(room_type="bedroom", zones=zones, room_polygon=[[0, 0], [1, 0], [1, 1], [0, 1]], north_vector=[0, -1]),
        furniture=furniture,
        intent=Intent(raw_text="", confidence=1.0),
        source_image_path="",
        vastu_strictness=VastuStrictness.BALANCED,
    )


def _optimizer(layout, strictness: str = "balanced", top_k: int = 4):
    spec = build_problem_spec(layout, layout.intent, strictness)
    return LayoutOptimizer(layout=layout, spec=spec, top_k=top_k, population=24, generations=20)


def test_optimizer_returns_candidates_within_bounds():
    layout = _room()
    opt = _optimizer(layout)
    candidates, _ = opt.optimize()

    assert len(candidates) >= 1
    for cand in candidates:
        for f in cand.furniture:
            # top-left must stay inside the normalized room
            assert -0.05 <= f.x <= 1.0
            assert -0.05 <= f.y <= 1.0
            # feasibility objective is capped at 1.0 in scoring; nothing should escape bounds badly
            cx, cy = f.center
            assert 0.0 <= cx <= 1.0
            assert 0.0 <= cy <= 1.0


def test_optimizer_respects_fixed_furniture():
    layout = _room()
    layout.furniture[1].movable = False
    original = (layout.furniture[1].x, layout.furniture[1].y)
    opt = _optimizer(layout, strictness="soft", top_k=2)
    candidates, _ = opt.optimize()
    for cand in candidates:
        fixed = next(f for f in cand.furniture if f.id == "2")
        assert (fixed.x, fixed.y) == original
