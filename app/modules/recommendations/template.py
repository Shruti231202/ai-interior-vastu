"""Deterministic, offline explanation generator.

Produces structured markdown describing what changed, why, trade-offs, and
Vastu notes. This guarantees the system always produces a high-quality
rationale even with no LLM configured.
"""
from __future__ import annotations

import math

from app.domain import RoomLayout
from app.modules.evaluation.scoring import ScoreSet
from app.modules.geometry.estimation import zone_of


def _zone_of_item(layout: RoomLayout, item) -> str:
    return zone_of(item.center, layout.geometry.zones)


def _movement_vector(before: RoomLayout, after: RoomLayout) -> list[dict]:
    """Compare item positions baseline vs optimized."""
    moves = []
    for fa in after.furniture:
        fb = before.item(fa.id)
        if fb is None:
            moves.append(
                {"id": fa.id, "name": fa.class_name.title(), "added": True, "zone": _zone_of_item(after, fa)}
            )
            continue
        if not fa.movable:
            continue
        dx = fa.center[0] - fb.center[0]
        dy = fa.center[1] - fb.center[1]
        dist = math.hypot(dx, dy)
        if dist < 0.03:
            continue
        moves.append(
            {
                "id": fa.id,
                "name": fa.class_name.title(),
                "from_zone": _zone_of_item(before, fb),
                "to_zone": _zone_of_item(after, fa),
                "distance": round(dist * 100),
                "from": [round(fb.x, 2), round(fb.y, 2)],
                "to": [round(fa.x, 2), round(fa.y, 2)],
            }
        )
    removed = [f.id for f in before.furniture if after.item(f.id) is None]
    for rid in removed:
        moves.append({"id": rid, "name": "Item", "removed": True})
    return moves


def _score_delta(before: ScoreSet, after: ScoreSet) -> list[dict]:
    names = [
        ("functionality", "Functionality"),
        ("aesthetics", "Aesthetics"),
        ("space_util", "Space utilization"),
        ("vastu", "Vastu compliance"),
        ("user_match", "User preference match"),
    ]
    out = []
    for key, label in names:
        delta = after.to_dict()[key] - before.to_dict()[key]
        if abs(delta) >= 0.5:
            out.append({"label": label, "before": before.to_dict()[key], "after": after.to_dict()[key], "delta": round(delta, 1)})
    return out


def generate_rationale(
    before: RoomLayout,
    after: RoomLayout,
    before_scores: ScoreSet,
    after_scores: ScoreSet,
    vastu_evals: list | None = None,
    movement_vectors: list | None = None,
) -> str:
    moves = movement_vectors or _movement_vector(before, after)
    deltas = _score_delta(before_scores, after_scores)

    moved = [m for m in moves if not m.get("added") and not m.get("removed")]
    added = [m for m in moves if m.get("added")]
    removed = [m for m in moves if m.get("removed")]

    overall_before = before_scores.to_dict()["overall"]
    overall_after = after_scores.to_dict()["overall"]
    overall_delta = overall_after - overall_before

    parts: list[str] = []

    # --- TL;DR ---
    tldr_parts = []
    if moved:
        tldr_parts.append(f"{len(moved)} item{'s' if len(moved) != 1 else ''} repositioned")
    if added:
        tldr_parts.append(f"{len(added)} added")
    if removed:
        tldr_parts.append(f"{len(removed)} removed")
    if not tldr_parts:
        tldr_parts.append("No furniture changes needed")
    score_note = f"overall score {'+' if overall_delta >= 0 else ''}{overall_delta:.0%}"
    parts.append(f"> **TL;DR** — {', '.join(tldr_parts)}. {score_note}.")
    parts.append("")

    parts.append("## Design rationale — Optimized layout")
    parts.append("")

    if not moves:
        parts.append("No furniture needed to move: the current arrangement already satisfies the design objectives within the detected constraints.")
    else:
        if moved:
            parts.append("### What moved and why")
            parts.append("")
            for m in moved[:10]:
                reasons = []
                if m["to_zone"] != m["from_zone"]:
                    reasons.append(f"repositioned from **{m['from_zone']}** to **{m['to_zone']}**")
                else:
                    reasons.append("slightly repositioned to improve circulation")
                parts.append(
                    f"- **{m['name']}** moved ~{m['distance']}cm — {', '.join(reasons)}."
                )
        if added:
            parts.append("")
            parts.append("### Added")
            parts.append("")
            for m in added:
                parts.append(f"- **{m['name']}** introduced in the **{m['zone']}** zone to satisfy your request.")
        if removed:
            parts.append("")
            parts.append("### Removed")
            for m in removed:
                parts.append(f"- **{m['name']}** removed per your requirement to free floor space.")

    if deltas:
        parts.append("")
        parts.append("### Score improvements")
        parts.append("")
        for d in deltas:
            arrow = "▲" if d["delta"] > 0 else "▼"
            parts.append(
                f"- **{d['label']}**: {d['before']:.0f} → {d['after']:.0f} ({arrow}{abs(d['delta']):.0f})"
            )

    if vastu_evals is not None:
        parts.append("")
        parts.append("### Vastu guidance")
        parts.append("")
        violated = [e for e in vastu_evals if e.status in ("violation", "partial") and e.status != "n/a"]
        compliant = [e for e in vastu_evals if e.status == "compliant"]
        if compliant:
            for e in compliant[:5]:
                parts.append(f"- ✅ Rule `{e.rule_id}` ({e.target}) — **compliant** in the {e.zone or 'N/A'} zone.")
        if violated:
            for e in violated[:5]:
                parts.append(f"- ⚠️ Rule `{e.rule_id}` ({e.target}) — {e.detail.get('satisfaction', 0):.0%} satisfied in {e.zone or 'N/A'}.")
        if not compliant and not violated:
            parts.append("- No Vastu rules were applicable to this room.")
        parts.append("")
        parts.append("> Vastu is offered as cultural design guidance, not professional expertise.")

    # --- Trade-offs ---
    decreases = [d for d in deltas if d["delta"] < 0]
    increases = [d for d in deltas if d["delta"] > 0]
    parts.append("")
    parts.append("### Trade-offs")
    parts.append("")
    if decreases:
        for d in decreases:
            parts.append(
                f"- **{d['label']}** decreased from {d['before']:.0f} to {d['after']:.0f} ({d['delta']:.0f}) — "
                f"this was traded off to improve other objectives."
            )
    if increases:
        top = max(increases, key=lambda d: d["delta"])
        parts.append(
            f"- Biggest gain: **{top['label']}** improved by {top['delta']:.0f} points."
        )
    parts.append(
        "- This layout was selected from a Pareto front of trade-off solutions — use *Generate another layout* to explore alternatives."
    )
    return "\n".join(parts)
