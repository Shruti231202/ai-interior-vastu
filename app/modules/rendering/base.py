"""Image rendering provider abstraction.

Providers implement ``render(layout, source_image_path) -> RenderResult``.
Available: ``diagram`` (offline, free) and ``replicate`` (FLUX/SDXL via API).
Adding a provider = implementing this interface and registering it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from app.domain import RoomLayout


@dataclass
class RenderResult:
    relative_path: str = ""
    status: str = "completed"  # completed | degraded
    provider: str = ""
    model: str = ""
    message: str = ""
    prompt: str = ""
    metadata: dict = field(default_factory=dict)


class RenderProvider(Protocol):
    provider_name: str

    def render(self, layout: RoomLayout, source_image_path: Path | None) -> RenderResult:
        ...
