"""Photoreal rendering via Replicate (FLUX / SDXL ControlNet pipelines).

Lazy-imports ``replicate`` so the core app runs without the package. Fails
gracefully with a degraded ``RenderResult`` if the token is missing or the API
errors, so the pipeline never hard-depends on the provider.
"""
from __future__ import annotations

from pathlib import Path

from app.core.config import settings
from app.core.logging import get_logger
from app.domain import RoomLayout
from app.modules.rendering.base import RenderResult
from app.services.storage import get_storage, new_relative_path

log = get_logger(__name__)


def build_prompt(layout: RoomLayout) -> str:
    style = ", ".join(layout.intent.style_tags) or "modern"
    items = sorted({f.class_name for f in layout.furniture})
    furniture = ", ".join(items) if items else "furnished"
    prompt = (
        f"photorealistic interior design render of a {layout.geometry.room_type or 'room'}, "
        f"{style} style, furnished with {furniture}. Soft natural daylight, "
        "clean composition, professional interior photography."
    )
    if layout.intent.raw_text:
        prompt += f" User request: {layout.intent.raw_text[:200]}."
    return prompt


def render_replicate(layout: RoomLayout, source_image_path: Path | None) -> RenderResult:
    prompt = build_prompt(layout)
    if not settings.REPLICATE_API_TOKEN:
        return RenderResult(
            status="degraded",
            provider="replicate",
            model=settings.IMAGE_PROVIDER_MODEL,
            message="Replicate API token not configured; photoreal render skipped.",
            prompt=prompt,
        )

    try:
        import replicate
        import base64

        if source_image_path and source_image_path.exists():
            data = base64.b64encode(source_image_path.read_bytes()).decode()
            mime = "image/png" if source_image_path.suffix == ".png" else "image/jpeg"
            image_input = f"data:{mime};base64,{data}"
        else:
            image_input = None

        input_payload: dict = {
            "prompt": prompt,
            "aspect_ratio": "1:1",
            "output_format": "png",
            "safety_tolerance": 4,
        }
        if image_input:
            input_payload["image"] = image_input
            input_payload["strength"] = 0.6

        output = replicate.run(settings.IMAGE_PROVIDER_MODEL, input=input_payload)
        url = output[0] if isinstance(output, list) else output

        import urllib.request

        rel = new_relative_path("renders", ".png")
        with urllib.request.urlopen(url, timeout=120) as resp:  # noqa: S310
            get_storage().save_bytes(rel, resp.read())
        return RenderResult(
            relative_path=rel,
            status="completed",
            provider="replicate",
            model=settings.IMAGE_PROVIDER_MODEL,
            message="Photoreal render generated via Replicate.",
            prompt=prompt,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("replicate render failed: %s", exc)
        return RenderResult(
            status="degraded",
            provider="replicate",
            model=settings.IMAGE_PROVIDER_MODEL,
            message=f"Photoreal render failed ({exc}); falling back to diagram.",
            prompt=prompt,
        )
