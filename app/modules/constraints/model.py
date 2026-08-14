"""Constraint model shared by the optimizer and the constraint builder."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.domain import Intent, RoomLayout
from app.modules.vastu import kb as vastu_kb


@dataclass
class SoftObjective:
    name: str  # functionality | aesthetics | space_util | vastu | user_match
    weight: float
    enabled: bool = True


@dataclass
class ProblemSpec:
    objectives: list[SoftObjective] = field(default_factory=list)
    vastu_rules_applicable: list[Any] = field(default_factory=list)

    def weight_of(self, name: str) -> float:
        for o in self.objectives:
            if o.name == name:
                return o.weight if o.enabled else 0.0
        return 0.0


def build_problem_spec(layout: RoomLayout, intent: Intent, vastu_strictness: str) -> ProblemSpec:
    """Translate user configuration into optimizer objectives/weights."""
    from app.core.config import settings

    vastu_weight = {"soft": 0.35, "balanced": 0.6, "strict": 0.85}.get(
        vastu_strictness, settings.vastu_weight
    )
    user_weight = 0.7 if intent.actions else 0.0

    spec = ProblemSpec(
        objectives=[
            SoftObjective("feasibility", weight=10.0),
            SoftObjective("functionality", weight=1.0),
            SoftObjective("aesthetics", weight=0.8),
            SoftObjective("space_util", weight=0.7),
            SoftObjective("vastu", weight=vastu_weight),
            SoftObjective("user_match", weight=user_weight),
        ]
    )
    spec.vastu_rules_applicable = [
        r for r in vastu_kb.get_rules() if r.applies_to_layout(layout, intent)
    ]
    return spec
