"""Offline 2D layout diagram renderer.

Always available and free. Draws a clean top-down floor plan of the optimized
layout (walls, door, north arrow, drop-shadowed furniture and a legend), used
as the "after" visual whenever a photoreal provider is not configured or fails.
"""
from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

from app.domain import RoomLayout
from app.modules.rendering.base import RenderResult
from app.services.storage import get_storage, new_relative_path

_SIZE = 640
_PAD = 54
_ZONE_LABELS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
_PALETTE = [
    (214, 69, 65),
    (46, 134, 171),
    (232, 168, 56),
    (78, 162, 105),
    (205, 92, 142),
    (105, 133, 190),
    (208, 122, 46),
    (126, 120, 180),
    (150, 150, 150),
    (88, 148, 150),
]
_FLOOR = (240, 238, 232)
_WALL = (70, 70, 74)


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in ("arial.ttf", "DejaVuSans.ttf", "segoeui.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _fit_label(draw: ImageDraw.ImageDraw, text: str, max_w: int, max_h: int) -> ImageFont.FreeTypeFont:
    size = 15
    while size > 9:
        font = _font(size)
        bbox = draw.textbbox((0, 0), text, font=font)
        if bbox[2] - bbox[0] <= max_w and bbox[3] - bbox[1] <= max_h:
            return font
        size -= 2
    return _font(9)


def render_diagram(layout: RoomLayout) -> RenderResult:
    img = Image.new("RGB", (_SIZE, _SIZE), (247, 246, 241))
    draw = ImageDraw.Draw(img, "RGBA")

    room_type = (layout.geometry.room_type or "Room").title()
    x0, y0 = _PAD, _PAD
    room_w = room_h = _SIZE - 2 * _PAD

    _draw_room_shell(draw, x0, y0, room_w, room_h)
    _draw_compass(draw, x0, y0, room_w, room_h)

    furniture = [f for f in layout.furniture if not _degenerate(f)]
    for idx, item in enumerate(furniture):
        _draw_item(draw, item, idx, x0, y0, room_w, room_h)

    _draw_legend(draw, furniture)
    _draw_caption(draw, room_type, furniture, layout)

    rel = new_relative_path("renders", ".png")
    storage = get_storage()
    buffer = img.convert("RGB")
    buffer.save(storage.resolve(rel), "PNG")
    return RenderResult(
        relative_path=rel,
        status="completed",
        provider="diagram",
        model="2d-floor-plan",
        message="2D floor plan generated (photoreal provider not configured).",
    )


def _degenerate(item) -> bool:
    """A near-full-frame box is the room floor, not a piece of furniture."""
    return item.width > 0.88 and item.height > 0.88


def _draw_room_shell(
    draw: ImageDraw.ImageDraw, x0: int, y0: int, w: int, h: int
) -> None:
    draw.rounded_rectangle(
        [x0, y0, x0 + w, y0 + h], radius=12, fill=_FLOOR, outline=_WALL, width=3
    )
    # subtle grid
    step = w // 8
    for i in range(1, 8):
        gx = x0 + i * step
        gy = y0 + i * step
        draw.line([(gx, y0), (gx, y0 + h)], fill=(222, 220, 214), width=1)
        draw.line([(x0, gy), (x0 + w, gy)], fill=(222, 220, 214), width=1)
    # door opening on the bottom wall (white gap + swing line)
    door_x = x0 + int(w * 0.55)
    door_w = int(w * 0.14)
    draw.rectangle([door_x, y0 + h - 3, door_x + door_w, y0 + h + 3], fill=(247, 246, 241))
    draw.arc(
        [door_x - door_w, y0 + h - door_w, door_x, y0 + h],
        start=0, end=90, fill=(120, 120, 125), width=2,
    )
    # window marker on the top wall
    win_x, win_w = x0 + int(w * 0.18), int(w * 0.22)
    draw.rectangle([win_x, y0 - 3, win_x + win_w, y0 + 3], fill=(255, 255, 255), outline=(120, 120, 125), width=2)


def _draw_compass(
    draw: ImageDraw.ImageDraw, x0: int, y0: int, w: int, h: int
) -> None:
    import math

    font = _font(12)
    cx, cy = x0 + w / 2, y0 + h / 2
    for i, name in enumerate(_ZONE_LABELS):
        ang = math.radians(i * 45.0)
        zx = cx + math.sin(ang) * w * 0.31
        zy = cy - math.cos(ang) * h * 0.31
        draw.text((zx, zy), name, fill=(150, 148, 142), font=font, anchor="mm")
    # north arrow (top-right corner of the room)
    ax, ay = x0 + w - 18, y0 + 16
    draw.polygon([(ax, ay - 8), (ax - 5, ay + 4), (ax + 5, ay + 4)], fill=(214, 69, 65))
    draw.text((ax, ay + 7), "N", fill=(70, 70, 74), font=font, anchor="mm")


def _draw_item(
    draw: ImageDraw.ImageDraw,
    item,
    idx: int,
    x0: int,
    y0: int,
    rw: int,
    rh: int,
) -> None:
    ix = x0 + item.x * rw
    iy = y0 + item.y * rh
    iw = max(item.width * rw, 6)
    ih = max(item.height * rh, 6)
    if item.movable:
        fill = _PALETTE[idx % len(_PALETTE)]
    else:
        fill = (175, 175, 178)  # fixed: grey
    # drop shadow
    draw.rounded_rectangle(
        [ix + 4, iy + 5, ix + iw + 4, iy + ih + 5],
        radius=7,
        fill=(0, 0, 0, 46),
    )
    draw.rounded_rectangle(
        [ix, iy, ix + iw, iy + ih], radius=7, fill=fill, outline=(30, 30, 34), width=2
    )
    label = item.display_name or item.class_name.replace("_", " ").title()
    if iw >= 46 and ih >= 30:
        font = _fit_label(draw, label, int(iw - 10), int(ih - 8))
        draw.text(
            (ix + iw / 2, iy + ih / 2), label, fill=(255, 255, 255),
            font=font, anchor="mm",
        )
    if not item.movable:
        # hatch marker for fixed pieces
        draw.line([(ix + 4, iy + ih - 4), (ix + iw - 4, iy + 4)], fill=(70, 70, 74), width=2)


def _draw_legend(
    draw: ImageDraw.ImageDraw, furniture
) -> None:
    swatch_size = 10
    x = _PAD
    y = _SIZE - 46
    font = _font(12)
    for idx, item in enumerate(furniture[:10]):
        label = (item.display_name or item.class_name.replace("_", " ").title()) + (" (fixed)" if not item.movable else "")
        fill = (175, 175, 178) if not item.movable else _PALETTE[idx % len(_PALETTE)]
        draw.rounded_rectangle([x, y, x + swatch_size, y + swatch_size], radius=2, fill=fill, outline=(90, 90, 94), width=1)
        draw.text((x + swatch_size + 5, y - 2), label, fill=(90, 90, 94), font=font, anchor="lm")
        tw = draw.textlength(label, font=font)
        x += swatch_size + 5 + tw + 14
        if x > _SIZE - 90:
            break


def _draw_caption(draw: ImageDraw.ImageDraw, room_type: str, furniture, layout) -> None:
    draw.text((_PAD, 10), f"Optimized floor plan — {room_type}", fill=(30, 30, 30), font=_font(18))
    movable = sum(1 for f in furniture if f.movable)
    draw.text(
        (_PAD, _SIZE - 22),
        f"{len(furniture)} items · {movable} movable · north offset {int(layout.geometry.north_vector.get('north_degrees', 0))}°",
        fill=(120, 118, 112),
        font=_font(12),
    )
