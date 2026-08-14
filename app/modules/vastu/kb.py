"""Vastu knowledge-base loader and rule evaluator.

The KB is pure data (YAML): adding a rule requires no code. Each rule carries a
source and confidence so results can be presented as guidance, not expertise.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from app.core.logging import get_logger
from app.domain import FurnitureItem, Intent, IntentActionType, RoomLayout
from app.modules.geometry.estimation import zone_of

log = get_logger(__name__)

RULES_DIR = Path(__file__).resolve().parent.parent.parent.parent / "vastu_rules"


@dataclass
class VastuRule:
    rule_id: str
    category: str
    zone: str = ""
    target: str = ""  # "room_type:X" | "class:X" | "center"
    heading: list[str] = field(default_factory=list)
    facing: list[str] = field(default_factory=list)
    weight: float = 0.5
    confidence: str = "low"
    rationale: str = ""
    source: str = ""
    condition: dict[str, Any] = field(default_factory=dict)

    def applies_to_layout(self, layout: RoomLayout, intent: Intent) -> bool:
        if self.target.startswith("room_type:"):
            expected = self.target.split(":", 1)[1]
            if layout.geometry.room_type != expected:
                return False
            return True
        if self.target == "center":
            return True
        if self.target.startswith("class:"):
            cls = self.target.split(":", 1)[1]
            if not any(f.class_name == cls for f in layout.furniture):
                return False
        # condition block, e.g. intent_action present
        cond = self.condition
        if "intent_action" in cond:
            wanted = set(cond["intent_action"])
            present = {a.type.value for a in intent.actions}
            if not wanted & present:
                return False
        return True


def load_kb() -> list[VastuRule]:
    rules: list[VastuRule] = []
    if not RULES_DIR.exists():
        return rules
    for path in sorted(RULES_DIR.glob("*.yaml")):
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            log.warning("skipping invalid vastu KB file %s", path.name)
            continue
        for raw in doc.get("rules", []):
            item = dict(raw)
            item.setdefault("category", doc.get("category", "misc"))
            rules.append(VastuRule(**item))
    log.info("loaded %d vastu rules", len(rules))
    return rules


_KB_CACHE: list[VastuRule] | None = None


def get_rules(force_reload: bool = False) -> list[VastuRule]:
    global _KB_CACHE
    if _KB_CACHE is None or force_reload:
        _KB_CACHE = load_kb()
    return _KB_CACHE


def _zone_center(zones: list, zone_name: str) -> tuple[float, float]:
    for z in zones:
        if z.name == zone_name:
            return z.cx, z.cy
    return 0.5, 0.5


def _distance(x1: float, y1: float, x2: float, y2: float) -> float:
    return ((x1 - x2) ** 2 + (y1 - y2) ** 2) ** 0.5


@dataclass
class RuleEval:
    rule_id: str
    zone: str
    target: str
    status: str  # compliant | violation | partial | n/a
    detail: dict[str, Any]


def evaluate_layout(layout: RoomLayout, intent: Intent | None = None) -> tuple[float, list[RuleEval]]:
    """Return (vastu_score 0..1, per-rule evaluations)."""
    intent = intent or layout.intent
    zones = layout.geometry.zones
    evaluations: list[RuleEval] = []
    scores: list[float] = []
    weights: list[float] = []

    for rule in get_rules():
        if not rule.applies_to_layout(layout, intent):
            evaluations.append(
                RuleEval(rule.rule_id, rule.zone, rule.target, "n/a", {"reason": "not applicable"})
            )
            continue

        if rule.target.startswith("room_type:"):
            zx, zy = _zone_center(zones, rule.zone)
            room_cx, room_cy = 0.5, 0.5
            dist = _distance(room_cx, room_cy, zx, zy)
            satisfaction = 1.0 if dist < 1e-6 else 1.0 - min(dist * 2.2, 1.0)
            status = "compliant" if satisfaction > 0.7 else "violation" if satisfaction < 0.4 else "partial"
            evaluations.append(
                RuleEval(
                    rule.rule_id, rule.zone, rule.target, status,
                    {"satisfaction": satisfaction, "zone_center": [zx, zy]},
                )
            )
            scores.append(satisfaction)
            weights.append(rule.weight)
            continue

        if rule.target == "center":
            heavy = [
                f for f in layout.furniture
                if f.category in ("storage", "appliance", "sleeping") and f.movable
            ]
            penalties = 0.0
            for f in heavy:
                cx, cy = f.center
                d = _distance(cx, cy, 0.5, 0.5)
                penalties += max(0.0, 1.0 - d / 0.45)
            satisfaction = max(0.0, 1.0 - penalties / max(len(heavy), 1))
            status = "compliant" if satisfaction > 0.7 else "violation" if satisfaction < 0.4 else "partial"
            evaluations.append(
                RuleEval(rule.rule_id, rule.zone, "center", status, {"satisfaction": satisfaction})
            )
            scores.append(satisfaction)
            weights.append(rule.weight)
            continue

        if rule.target.startswith("class:"):
            cls = rule.target.split(":", 1)[1]
            items = [f for f in layout.furniture if f.class_name == cls]
            if not items:
                continue
            per_item: list[float] = []
            for f in items:
                cx, cy = f.center
                zname = zone_of((cx, cy), zones)
                if rule.zone and zname == rule.zone:
                    per_item.append(1.0)
                elif rule.zone:
                    zx, zy = _zone_center(zones, rule.zone)
                    d = _distance(cx, cy, zx, zy)
                    per_item.append(max(0.0, 1.0 - min(d * 2.0, 1.0)))
                else:
                    per_item.append(0.8)  # orientation-only rule, no zone target
            satisfaction = sum(per_item) / len(per_item)
            status = "compliant" if satisfaction > 0.7 else "violation" if satisfaction < 0.4 else "partial"
            evaluations.append(
                RuleEval(
                    rule.rule_id, rule.zone, f"class:{cls}", status,
                    {"satisfaction": satisfaction, "items": len(items)},
                )
            )
            scores.append(satisfaction)
            weights.append(rule.weight)

    if not weights:
        return 1.0, evaluations
    score = sum(s * w for s, w in zip(scores, weights)) / sum(weights)
    return float(score), evaluations


def rules_as_markdown() -> str:
    lines = ["## Vastu guidance used by this design\n"]
    for rule in get_rules():
        lines.append(f"- **{rule.rule_id}** ({rule.category}): {rule.rationale} — {rule.source}")
    return "\n".join(lines)
