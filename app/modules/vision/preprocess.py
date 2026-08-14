"""Image preprocessing: validation, EXIF handling, resizing, blur guard."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import settings
from app.core.exceptions import ValidationFailed

_EXT_BY_MAGIC = {
    b"\xff\xd8\xff": ".jpg",
    b"\x89PNG\r\n\x1a\n": ".png",
    b"RIFF": ".webp",
}


def sniff_extension(data: bytes) -> str:
    for magic, ext in _EXT_BY_MAGIC.items():
        if data.startswith(magic):
            return ext
    raise ValidationFailed("Unsupported image type. Allowed: JPG, PNG, WEBP.", code="bad_image")


def validate_image_bytes(data: bytes) -> None:
    if not data:
        raise ValidationFailed("Empty file uploaded.", code="bad_image")
    if len(data) > settings.MAX_UPLOAD_BYTES:
        raise ValidationFailed("Image exceeds 20 MB limit.", code="bad_image")
    sniff_extension(data)


def load_rgb(path: Path) -> np.ndarray:
    """Load image, fix EXIF orientation, return RGB ndarray."""
    try:
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)
            im = im.convert("RGB")
            return np.array(im)
    except UnidentifiedImageError as exc:
        raise ValidationFailed("File is not a valid image.", code="bad_image") from exc


def preprocess_image(src: Path, dst: Path, max_edge: int = 1280) -> tuple[int, int]:
    """Resize (preserving aspect) and save JPEG to ``dst``. Returns (w, h)."""
    rgb = load_rgb(src)
    h, w = rgb.shape[:2]
    scale = min(1.0, max_edge / max(h, w))
    if scale < 1.0:
        rgb = cv2.resize(rgb, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    dst.parent.mkdir(parents=True, exist_ok=True)
    ok = cv2.imwrite(str(dst), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 92])
    if not ok:
        raise ValidationFailed("Could not save processed image.", code="bad_image")
    h, w = rgb.shape[:2]
    return w, h


def is_blurry(rgb: np.ndarray, threshold: float = 100.0) -> bool:
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var()) < threshold
