"""Scene understanding: room type, style tags, intent parsing.

Intent parsing is rule-based (deterministic, offline) with an optional LLM
hook behind the same interface.
"""
from __future__ import annotations

import re

from app.domain import Intent, IntentAction, IntentActionType

STYLE_KEYWORDS = {
    "modern": ["modern", "contemporary", "sleek", "minimalist", "minimal"],
    "minimalist": ["minimal", "clean", "uncluttered", "simple"],
    "rustic": ["rustic", "wooden", "cottage", "farmhouse"],
    "classic": ["classic", "traditional", "elegant", "vintage", "antique"],
    "industrial": ["industrial", "loft", "brick", "metal"],
    "scandinavian": ["scandinavian", "nordic", "hygge"],
    "luxury": ["luxury", "premium", "high-end", "opulent", "classy"],
    "cozy": ["cozy", "warm", "comfy", "soft"],
    "bright": ["bright", "airy", "light", "sunny"],
    "green": ["plants", "botanical", "green", "nature"],
}

ROOM_KEYWORDS = {
    "bedroom": ["bedroom", "sleep", "night"],
    "living room": ["living", "lounge", "tv room"],
    "kitchen": ["kitchen", "cooking"],
    "study": ["study", "office", "work", "desk", "reading", "bookshelf"],
    "dining": ["dining", "eat"],
}

ACTION_PATTERNS: list[tuple[IntentActionType, str, list[str]]] = [
    (IntentActionType.RESTYLE, r"\b(make|turn|redesign|transform|restyle|style)\b", ["targets"]),
    (IntentActionType.ADD, r"\b(add|place|include|install|put in|introduce|set up)\b", ["targets"]),
    (IntentActionType.REMOVE, r"\b(remove|replace|get rid of|drop|discard|swap out)\b", ["targets"]),
    (IntentActionType.REARRANGE, r"\b(rearrange|reposition|move|reorganize|relocate|re-arrange)\b", ["targets"]),
    (IntentActionType.LIGHTING, r"\b(lighting|light|illuminat|brighter)\b", []),
    (IntentActionType.VASTU, r"\b(vastu|vaastu)\b", []),
]

OBJECT_KEYWORDS = {
    "couch": ["sofa", "couch", "seat", "loung"],
    "bed": ["bed"],
    "chair": ["chair", "seating", "stool"],
    "dining table": ["dining table", "table"],
    "tv": ["tv", "television"],
    "study table": ["study table", "desk", "workstation", "writing desk"],
    "bookshelf": ["bookshelf", "bookcase", "shelf", "storage shelf"],
    "wardrobe": ["wardrobe", "almirah", "closet", "cupboard"],
    "storage": ["storage", "cabinet", "drawer", "shelving", "organizer"],
    "mirror": ["mirror"],
    "potted plant": ["plant", "greenery", "indoor plant"],
    "lamp": ["lamp", "light"],
    "coffee table": ["coffee table", "center table", "side table"],
}


def parse_intent(text: str) -> Intent:
    text = text or ""
    low = text.lower()
    intent = Intent(raw_text=text)

    for tag, keywords in STYLE_KEYWORDS.items():
        if any(k in low for k in keywords):
            intent.style_tags.append(tag)

    for room, keywords in ROOM_KEYWORDS.items():
        if any(k in low for k in keywords):
            intent.rooms_mentioned.append(room)

    # action-level parse with simple target extraction
    for action_type, pattern, _ in ACTION_PATTERNS:
        if re.search(pattern, low):
            action = IntentAction(type=action_type)
            if action_type == IntentActionType.ADD:
                targets = _find_object_targets(low)
                if targets:
                    action.targets = targets
                    action.params["category"] = targets[0]
            intent.actions.append(action)

    intent.confidence = min(1.0, 0.3 + 0.2 * len(intent.actions) + 0.1 * len(intent.style_tags))
    return intent


def _find_object_targets(low: str) -> list[str]:
    found: list[str] = []
    for obj, keywords in OBJECT_KEYWORDS.items():
        if any(k in low for k in keywords):
            found.append(obj)
    return found


def parse_intent_with_llm(text: str) -> Intent:
    """Optional LLM path. Falls back to rule-based if unavailable/not configured."""
    intent = parse_intent(text)
    try:
        from app.services.llm import llm_parse_intent

        if llm_parse_intent is not None:
            return llm_parse_intent(text) or intent
    except Exception:  # noqa: BLE001
        pass
    return intent
