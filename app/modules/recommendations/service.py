"""Recommendation service: template by default, LLM when configured."""
from __future__ import annotations

from app.core.config import settings
from app.core.logging import get_logger
from app.domain import RoomLayout
from app.modules.evaluation.scoring import ScoreSet
from app.modules.recommendations.template import generate_rationale

log = get_logger(__name__)


def generate_recommendation(
    before: RoomLayout,
    after: RoomLayout,
    before_scores: ScoreSet,
    after_scores: ScoreSet,
    vastu_evals: list | None = None,
) -> str:
    rationale = generate_rationale(
        before, after, before_scores, after_scores, vastu_evals=vastu_evals
    )
    if settings.LLM_PROVIDER == "template":
        return rationale
    try:
        from app.services.llm import llm_rewrite_rationale

        if llm_rewrite_rationale is not None:
            polished = llm_rewrite_rationale(rationale)
            if polished:
                return polished
    except Exception as exc:  # noqa: BLE001
        log.warning("LLM rationale rewrite failed; using template: %s", exc)
    return rationale
