"""Unit tests for the offline 2D floor-plan renderer."""
from __future__ import annotations

from PIL import Image

from app.domain import FurnitureItem, Intent, RoomGeometry, RoomLayout, VastuStrictness, Zone
from app.modules.rendering.diagram import render_diagram
from app.services.storage import get_storage


def _layout(furniture: list[FurnitureItem] | None = None) -> RoomLayout:
    zones = [Zone(name="N", cx=0.5, cy=0.12, radius=0.25), Zone(name="CENTER", cx=0.5, cy=0.5, radius=0.22)]
    return RoomLayout(
        geometry=RoomGeometry(
            room_type="bedroom",
            room_polygon=[[0, 0], [1, 0], [1, 1], [0, 1]],
            north_vector={"north_degrees": 0.0, "nx": 0.0, "ny": -1.0},
            zones=zones,
        ),
        furniture=furniture
        if furniture is not None
        else [
            FurnitureItem(id="1", class_name="bed", display_name="Bed", width=0.44, height=0.22, x=0.30, y=0.64, movable=True),
            FurnitureItem(id="2", class_name="wardrobe", display_name="Wardrobe", width=0.11, height=0.17, x=0.08, y=0.42, movable=False),
            FurnitureItem(id="3", class_name="bedside table", display_name="Bedside Table", width=0.09, height=0.09, x=0.78, y=0.64, movable=True),
        ],
        intent=Intent(),
        vastu_strictness=VastuStrictness.BALANCED,
    )


def test_render_produces_valid_png():
    result = render_diagram(_layout())
    assert result.status == "completed"
    assert result.provider == "diagram"
    path = get_storage().resolve(result.relative_path)
    assert path.exists()
    img = Image.open(path)
    assert img.format == "PNG"
    assert img.size == (640, 640)


def test_render_skips_degenerate_full_frame_item():
    layout = _layout(
        [
            FurnitureItem(id="1", class_name="bed", display_name="Bed", width=0.44, height=0.22, x=0.30, y=0.64, movable=True),
            FurnitureItem(id="floor", class_name="item", display_name="Item", width=0.95, height=0.95, x=0.0, y=0.0, movable=True),
        ]
    )
    result = render_diagram(layout)
    assert result.status == "completed"
    assert get_storage().resolve(result.relative_path).exists()


def test_render_empty_furniture_still_succeeds():
    result = render_diagram(_layout(furniture=[]))
    assert result.status == "completed"
    assert get_storage().resolve(result.relative_path).exists()
