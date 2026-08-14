"""Layout evaluation: 0-100 scores per objective + overall aggregation."""
from __future__ import annotations

from dataclasses import dataclass, field

from app.domain import Intent, IntentActionType, RoomLayout
from app.modules.constraints.model import ProblemSpec
from app.modules.design_rules import engine as rules
from app.modules.vastu import kb as vastu_kb


@dataclass
class ScoreSet:
    feasibility: float = 0.0
    functionality: float = 0.0
    aesthetics: float = 0.0
    space_util: float = 0.0
    vastu: float = 0.0
    user_match: float = 0.0
    overall: float = 0.0
    weights: dict = field(default_factory=dict)
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "feasibility": round(self.feasibility, 1),
            "functionality": round(self.functionality, 1),
            "aesthetics": round(self.aesthetics, 1),
            "space_util": round(self.space_util, 1),
            "vastu": round(self.vastu, 1),
            "user_match": round(self.user_match, 1),
            "overall": round(self.overall, 1),
            "weights": self.weights,
        }


def _user_match(layout: RoomLayout, intent: Intent) -> float:
    """Fraction of requested intent actions satisfied by the item set/layout."""
    if not intent.actions:
        return 1.0
    satisfied = 0.0
    total = 0.0
    classes = {f.class_name for f in layout.furniture}
    for action in intent.actions:
        if action.type in (IntentActionType.ADD, IntentActionType.REMOVE):
            total += 1.0
            if not action.targets:
                continue
            if action.type == IntentActionType.ADD:
                if any(t in classes or t.split(" ")[0] in " ".join(classes) for t in action.targets):
                    satisfied += 1.0
            else:
                if not any(t in classes for t in action.targets):
                    satisfied += 1.0
        else:
            total += 1.0
            satisfied += 1.0
    return satisfied / max(total, 1.0)


def evaluate_layout(
    layout: RoomLayout,
    intent: Intent | None = None,
    spec: ProblemSpec | None = None,
) -> ScoreSet:
    intent = intent or layout.intent
    weights = {
        "feasibility": (spec.weight_of("feasibility") if spec else 10.0) or 10.0,
        "functionality": (spec.weight_of("functionality") if spec else 1.0) or 1.0,
        "aesthetics": (spec.weight_of("aesthetics") if spec else 0.8) or 0.8,
        "space_util": (spec.weight_of("space_util") if spec else 0.7) or 0.7,
        "vastu": (spec.weight_of("vastu") if spec else 0.45) or 0.0,
        "user_match": 0.8,
    }

    feasibility = 100.0 * max(
        0.0,
        1.0
        - (rules.total_overlap(layout) + rules.containment_violations(layout)) / max(len(layout.furniture), 1),
    )
    functionality = 100.0 * (0.6 * rules.corridor_score(layout) + 0.4 * rules.adjacency_score(layout))
    aesthetics = 100.0 * (0.7 * rules.balance_score(layout) + 0.3 * rules.clutter_score(layout))
    space_util = 100.0 * max(
        0.0,
        1.0 - min(sum(f.width * f.height for f in layout.furniture if f.movable), 1.0),
    )
    vastu_score, evaluations = vastu_kb.evaluate_layout(layout, intent)
    vastu = 100.0 * vastu_score
    user_match = 100.0 * _user_match(layout, intent)

    wsum = sum(weights.values())
    base = (
        weights["feasibility"] * feasibility
        + weights["functionality"] * functionality
        + weights["aesthetics"] * aesthetics
        + weights["space_util"] * space_util
        + weights["vastu"] * vastu
        + weights["user_match"] * user_match
    ) / wsum
    overall = base * (feasibility / 100.0)

    return ScoreSet(
        feasibility=feasibility,
        functionality=functionality,
        aesthetics=aesthetics,
        space_util=space_util,
        vastu=vastu,
        user_match=user_match,
        overall=overall,
        weights={k: round(v, 3) for k, v in weights.items()},
        details={"vastu_evaluations": evaluations},
    )
