"""Helpers to apply user intent ADD/REMOVE to the item set before optimization."""
from __future__ import annotations

from app.domain import FurnitureItem, Intent, IntentActionType, RoomLayout, Zone
from app.modules.vastu import kb as vastu_kb

DEFAULT_SIZES: dict[str, tuple[float, float]] = {
    "study table": (0.28, 0.16),
    "bookshelf": (0.16, 0.26),
    "wardrobe": (0.14, 0.3),
    "storage": (0.28, 0.18),
    "mirror": (0.16, 0.1),
    "potted plant": (0.09, 0.09),
    "lamp": (0.06, 0.06),
    "coffee table": (0.3, 0.2),
    "bed": (0.5, 0.4),
    "dining table": (0.4, 0.4),
    "chair": (0.12, 0.12),
    "couch": (0.45, 0.22),
    "tv": (0.14, 0.08),
}

# class -> preferred compass zone (from Vastu KB / design guidance)
PREFERRED_ZONE: dict[str, str] = {
    "study table": "NE",
    "bookshelf": "NE",
    "storage": "S",
    "bed": "SW",
    "dining table": "W",
    "wardrobe": "S",
    "mirror": "NE",
    "potted plant": "NE",
}


def _zone_center(zones: list[Zone], name: str) -> tuple[float, float]:
    for z in zones:
        if z.name == name:
            return z.cx, z.cy
    return 0.5, 0.5


def apply_intent_edits(layout: RoomLayout, intent: Intent) -> RoomLayout:
    """Return a new layout with REMOVE actions applied and ADD items inserted."""
    classes = [f.class_name for f in layout.furniture]
    remove_targets = set()
    for action in intent.wants(IntentActionType.REMOVE):
        remove_targets.update(action.targets)

    kept = [
        f
        for f in layout.furniture
        if not any(t in f.class_name for t in remove_targets)
    ]
    layout.furniture = kept

    for action in intent.wants(IntentActionType.ADD):
        for target in action.targets:
            if any(t in target or target in c for c in classes for t in [target]):
                continue
            if target not in DEFAULT_SIZES:
                continue
            w, h = DEFAULT_SIZES[target]
            zone_name = PREFERRED_ZONE.get(target, "CENTER")
            cx, cy = _zone_center(layout.geometry.zones, zone_name)
            item = FurnitureItem(
                id=f"new_{target.replace(' ', '_')}_{len(layout.furniture)}",
                class_name=target,
                display_name=target.title(),
                category=_category_for(target),
                width=w,
                height=h,
                x=max(0.0, cx - w / 2),
                y=max(0.0, cy - h / 2),
                movable=True,
                confidence=1.0,
            )
            layout.furniture.append(item)
            classes.append(target)
    return layout


def _category_for(class_name: str) -> str:
    return {
        "bed": "sleeping",
        "couch": "seating",
        "chair": "seating",
        "dining table": "table",
        "study table": "table",
        "coffee table": "table",
        "bookshelf": "storage",
        "wardrobe": "storage",
        "storage": "storage",
        "tv": "entertainment",
        "potted plant": "decor",
        "lamp": "decor",
        "mirror": "decor",
    }.get(class_name, "furniture")
