"""Render service: selects the configured provider and applies diagram fallback."""
from __future__ import annotations

from pathlib import Path

from app.core.config import settings
from app.core.logging import get_logger
from app.domain import RoomLayout
from app.modules.rendering.base import RenderResult
from app.modules.rendering.diagram import render_diagram
from app.modules.rendering.replicate_provider import render_replicate
from app.services.storage import get_storage

log = get_logger(__name__)


def render_layout(layout: RoomLayout, source_image_path: Path | None = None) -> RenderResult:
    if settings.IMAGE_PROVIDER == "replicate":
        result = render_replicate(layout, source_image_path)
        if result.status == "degraded":
            result = _fallback_diagram(layout, previous=result)
        return result

    return render_diagram(layout)


def _fallback_diagram(layout: RoomLayout, previous: RenderResult) -> RenderResult:
    result = render_diagram(layout)
    result.message = f"{previous.message} {result.message}"
    return result
