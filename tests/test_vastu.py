"""Unit tests for the Vastu knowledge-base loader and evaluator."""
from __future__ import annotations

from app.domain import FurnitureItem, Intent, RoomGeometry, RoomLayout, VastuStrictness, Zone
from app.modules.vastu.kb import get_rules, evaluate_layout


def _layout(zone: str, furniture_class: str = "bed") -> RoomLayout:
    zones = [
        Zone(name="NE", cx=0.2, cy=0.2, radius=0.15),
        Zone(name="SE", cx=0.8, cy=0.2, radius=0.15),
        Zone(name="SW", cx=0.8, cy=0.8, radius=0.15),
        Zone(name="NW", cx=0.2, cy=0.8, radius=0.15),
        Zone(name="CENTER", cx=0.5, cy=0.5, radius=0.15),
    ]
    center = next(z for z in zones if z.name == zone)
    item = FurnitureItem(
        id="1",
        class_name=furniture_class,
        display_name=furniture_class.title(),
        width=0.3,
        height=0.3,
        x=center.cx,
        y=center.cy,
        movable=True,
        confidence=0.9,
        category="sleeping" if furniture_class == "bed" else "furniture",
    )
    return RoomLayout(
        geometry=RoomGeometry(room_type="bedroom", zones=zones, room_polygon=[], north_vector=[0, -1]),
        furniture=[item],
        intent=Intent(raw_text="", confidence=1.0),
        source_image_path="",
        vastu_strictness=VastuStrictness.BALANCED,
    )


def test_rules_load():
    rules = get_rules(force_reload=True)
    assert len(rules) > 0
    ids = {r.rule_id for r in rules}
    assert "VASTU_BED_HEAD_EAST_SOUTH" in ids
    for r in rules:
        assert r.category


def test_evaluate_bedroom_returns_score_and_evals():
    layout = _layout("SW", "bed")
    score, evals = evaluate_layout(layout, layout.intent)
    assert 0.0 <= score <= 1.0
    assert isinstance(evals, list)
    applied = [e for e in evals if e.status != "n/a"]
    assert applied, "expected at least one applicable Vastu rule for a bedroom"


def test_center_rule_penalizes_heavy_furniture_center():
    bad = _layout("CENTER", "bed")  # bed right in the middle -> penalty
    good = _layout("SW", "bed")
    bad_score, _ = evaluate_layout(bad, bad.intent)
    good_score, _ = evaluate_layout(good, good.intent)
    assert bad_score < good_score


def test_rules_as_markdown():
    from app.modules.vastu.kb import rules_as_markdown

    md = rules_as_markdown()
    assert md.startswith("## Vastu")
    assert "VASTU" in md
