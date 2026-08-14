"""Interior-design rule engine: deterministic metrics over a RoomLayout.

Pure functions so they are trivially unit-testable and reusable by the
optimizer objectives and by the scoring layer.
"""
from __future__ import annotations

import math

from app.domain import FurnitureItem, RoomLayout

MIN_CORRIDOR = 0.10  # normalized room units (~60 cm on a 6 m room)
DESIRED_ADJACENCY: dict[str, list[str]] = {
    "bed": ["chair", "potted plant"],
    "couch": ["dining table", "chair", "potted plant"],
    "study table": ["chair"],
    "dining table": ["chair"],
}


def _center(f: FurnitureItem) -> tuple[float, float]:
    return f.center


def _dist(f1: FurnitureItem, f2: FurnitureItem) -> float:
    (ax, ay), (bx, by) = _center(f1), _center(f2)
    return math.hypot(ax - bx, ay - by)


def items_overlap(f1: FurnitureItem, f2: FurnitureItem, margin: float = 0.02) -> bool:
    x1, y1 = f1.x - margin, f1.y - margin
    x2, y2 = f1.x + f1.width + margin, f1.y + f1.height + margin
    u1, v1 = f2.x - margin, f2.y - margin
    u2, v2 = f2.x + f2.width + margin, f2.y + f2.height + margin
    return not (x2 <= u1 or u2 <= x1 or y2 <= v1 or v2 <= y1)


def total_overlap(layout: RoomLayout) -> float:
    items = layout.furniture
    total = 0.0
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if items_overlap(items[i], items[j]):
                total += 1.0
    return total


def containment_violations(layout: RoomLayout) -> int:
    n = 0
    for f in layout.furniture:
        if f.x < -0.01 or f.y < -0.01 or f.x + f.width > 1.01 or f.y + f.height > 1.01:
            n += 1
    return n


def corridor_score(layout: RoomLayout) -> float:
    """Approximate walking-space quality: free-floor ratio combined with a
    min-gap term between every pair of items."""
    items = [f for f in layout.furniture if f.movable]
    if not items:
        return 1.0
    occupied = 0.0
    for f in items:
        occupied += f.width * f.height
    free_ratio = max(0.0, 1.0 - min(occupied, 1.0))

    gaps: list[float] = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i], items[j]
            d = _dist(a, b)
            clearance = d - (a.width + b.width) / 2 - (a.height + b.height) / 2
            gaps.append(clearance)
    if not gaps:
        min_gap = 0.2
    else:
        min_gap = min(gaps)
    gap_term = min(1.0, max(0.0, min_gap / MIN_CORRIDOR))
    # blend: 55% free ratio, 45% minimum gap
    return 0.55 * free_ratio + 0.45 * gap_term


def adjacency_score(layout: RoomLayout) -> float:
    total = 0.0
    count = 0
    for f in layout.furniture:
        partners = DESIRED_ADJACENCY.get(f.class_name, [])
        for want in partners:
            matches = [g for g in layout.furniture if g.class_name == want and g is not f]
            if not matches:
                continue
            count += 1
            nearest = min(_dist(f, g) for g in matches)
            if nearest <= 0.35:
                total += 1.0
            elif nearest <= 0.5:
                total += 0.5
    return total / max(count, 1)


def balance_score(layout: RoomLayout) -> float:
    """Symmetry of layout mass about the room centre."""
    left = right = top = bottom = 0.0
    for f in layout.furniture:
        cx, cy = f.center
        m = f.width * f.height
        if cx < 0.5:
            left += m
        else:
            right += m
        if cy < 0.5:
            top += m
        else:
            bottom += m
    total = left + right or 1.0
    total2 = top + bottom or 1.0
    x_bal = 1.0 - abs(left - right) / total
    y_bal = 1.0 - abs(top - bottom) / total2
    return 0.5 * x_bal + 0.5 * y_bal


def clutter_score(layout: RoomLayout) -> float:
    """Penalise overcrowding: max items per zone cell (3x3 grid)."""
    grid: dict[tuple[int, int], int] = {}
    for f in layout.furniture:
        if not f.movable:
            continue
        cx, cy = f.center
        cell = (min(int(cx * 3), 2), min(int(cy * 3), 2))
        grid[cell] = grid.get(cell, 0) + 1
    worst = max(grid.values()) if grid else 0
    if worst <= 2:
        return 1.0
    return max(0.0, 1.0 - (worst - 2) * 0.25)
