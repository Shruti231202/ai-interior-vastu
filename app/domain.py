"""Domain data structures shared across pipeline stages.

This module is the decoupling contract: vision/geometry produce a ``RoomLayout``,
the optimizer consumes one and produces new ones, and evaluation/rendering/
recommendations read them back. No module should depend on another module's
internal representations.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class VastuStrictness(str, Enum):
    SOFT = "soft"
    BALANCED = "balanced"
    STRICT = "strict"

    @property
    def weight(self) -> float:
        return {"soft": 0.35, "balanced": 0.6, "strict": 0.85}[self.value]


class IntentActionType(str, Enum):
    RESTYLE = "restyle"
    ADD = "add"
    REMOVE = "remove"
    REARRANGE = "rearrange"
    LIGHTING = "lighting"
    VASTU = "vastu"


@dataclass
class IntentAction:
    type: IntentActionType
    targets: list[str] = field(default_factory=list)
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class Intent:
    actions: list[IntentAction] = field(default_factory=list)
    style_tags: list[str] = field(default_factory=list)
    palette: list[str] = field(default_factory=list)
    rooms_mentioned: list[str] = field(default_factory=list)
    raw_text: str = ""
    confidence: float = 0.5

    def wants(self, action: IntentActionType) -> list[IntentAction]:
        return [a for a in self.actions if a.type == action]


@dataclass
class FurnitureItem:
    id: str
    class_name: str
    width: float  # normalized room units
    height: float
    x: float  # top-left x (normalized 0..1)
    y: float  # top-left y
    angle: float = 0.0  # degrees, 0 = aligned to room grid
    movable: bool = True
    confidence: float = 1.0
    display_name: str = ""
    bbox_xyxy: list[float] = field(default_factory=list)
    polygon: list[list[float]] = field(default_factory=list)
    footprint_in_room: list[list[float]] = field(default_factory=list)
    category: str = "furniture"
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.width / 2.0, self.y + self.height / 2.0)

    def copy(self) -> "FurnitureItem":
        return FurnitureItem(
            id=self.id,
            class_name=self.class_name,
            width=self.width,
            height=self.height,
            x=self.x,
            y=self.y,
            angle=self.angle,
            movable=self.movable,
            confidence=self.confidence,
            display_name=self.display_name,
            bbox_xyxy=list(self.bbox_xyxy),
            polygon=[list(p) for p in self.polygon],
            footprint_in_room=[list(p) for p in self.footprint_in_room],
            category=self.category,
            metadata=dict(self.metadata),
        )


@dataclass
class Zone:
    """A named area of the room in normalized coordinates (fractional center)."""

    name: str
    cx: float
    cy: float
    radius: float


@dataclass
class RoomGeometry:
    room_type: str = ""
    width_px: int = 0
    height_px: int = 0
    room_polygon: list[list[float]] = field(default_factory=list)  # normalized 0..1
    floor_mask_path: str = ""
    depth_map_path: str = ""
    north_vector: dict[str, float] = field(default_factory=dict)  # {"nx":..,"ny":..} screen->north
    confidence: float = 0.0
    camera_height: float = 1.5  # heuristic, meters
    scale_meters_per_unit: float = 1.0  # meters per normalized unit
    door_zones: list[list[float]] = field(default_factory=list)
    window_zones: list[list[float]] = field(default_factory=list)
    zones: list[Zone] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def area(self) -> float:
        return 1.0  # normalized square


@dataclass
class RoomLayout:
    geometry: RoomGeometry = field(default_factory=RoomGeometry)
    furniture: list[FurnitureItem] = field(default_factory=list)
    intent: Intent = field(default_factory=Intent)
    source_image_path: str = ""
    annotations_path: str = ""
    vastu_strictness: VastuStrictness = VastuStrictness.BALANCED

    def item(self, item_id: str) -> FurnitureItem | None:
        for f in self.furniture:
            if f.id == item_id:
                return f
        return None

    def as_dict(self) -> dict[str, Any]:
        return {
            "geometry": self.geometry,
            "furniture": self.furniture,
            "intent": self.intent,
        }

    def to_json(self) -> dict[str, Any]:
        return {
            "room_type": self.geometry.room_type,
            "north_vector": self.geometry.north_vector,
            "furniture": [self._item_to_json(f) for f in self.furniture],
            "intent_actions": [self._action_to_json(a) for a in self.intent.actions],
            "style_tags": self.intent.style_tags,
        }

    @staticmethod
    def _item_to_json(f: FurnitureItem) -> dict[str, Any]:
        return {
            "id": f.id,
            "class_name": f.class_name,
            "width": f.width,
            "height": f.height,
            "x": f.x,
            "y": f.y,
            "angle": f.angle,
            "movable": f.movable,
            "confidence": f.confidence,
            "category": f.category,
        }

    @staticmethod
    def _action_to_json(a: IntentAction) -> dict[str, Any]:
        return {"type": a.type.value, "targets": a.targets, "params": a.params}
