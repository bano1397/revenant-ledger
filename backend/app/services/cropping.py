"""Crop geometry and rendering for ledger page rows.

Pure functions. The crop endpoint and the Corrections_Logger both call
``render_crop(image_bytes, bbox)``, so their pixels and dimensions are
identical by construction.
"""

from __future__ import annotations

import io
import math
import numbers
from dataclasses import dataclass
from typing import Any

from PIL import Image

CROP_PADDING_FRACTION = 0.02
CROP_MIN_PIXELS = 32
CROP_MAX_LONG_SIDE = 1600

# Modes that survive PNG encoding and LANCZOS resizing unchanged.
_KEEP_MODES = frozenset({"L", "LA", "RGB", "RGBA"})


@dataclass(frozen=True)
class PixelRect:
    """Pixel rectangle; ``right`` and ``bottom`` are exclusive."""

    left: int
    top: int
    right: int
    bottom: int


@dataclass(frozen=True)
class CropResult:
    png: bytes
    width: int
    height: int
    rect: PixelRect
    whole_page: bool


def _is_finite_real(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return False
    try:
        return math.isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


def is_valid_bbox(b: tuple[Any, Any, Any, Any]) -> bool:
    """True when ``b`` is (x_min, y_min, x_max, y_max), finite reals in 0..1, min <= max."""
    try:
        if len(b) != 4:
            return False
        x_min, y_min, x_max, y_max = b
    except (TypeError, ValueError):
        return False
    if not all(_is_finite_real(v) for v in (x_min, y_min, x_max, y_max)):
        return False
    if not all(0 <= v <= 1 for v in (x_min, y_min, x_max, y_max)):
        return False
    return x_min <= x_max and y_min <= y_max


def _is_full_page_fallback(b: tuple[Any, Any, Any, Any]) -> bool:
    return tuple(b) == (0.0, 0.0, 1.0, 1.0)


def _axis_range(lo: float, hi: float, extent: int) -> tuple[int, int]:
    """Padded, outward-rounded, at least 1 px, grown to min(32, extent) inside [0, extent]."""
    pad = CROP_PADDING_FRACTION * extent
    start = math.floor(max(0.0, lo * extent - pad))
    end = math.ceil(min(float(extent), hi * extent + pad))
    start = min(max(start, 0), extent)
    end = min(max(end, 0), extent)

    if end - start < 1:
        end = min(extent, start + 1)
        if start == end:
            start = extent - 1

    target = min(CROP_MIN_PIXELS, extent)
    size = end - start
    if size < target:
        extra = target - size
        before = extra // 2
        start -= before
        end += extra - before
        if start < 0:
            end -= start
            start = 0
        if end > extent:
            start -= end - extent
            end = extent
    return start, end


def compute_crop_rect(
    bbox: tuple[Any, Any, Any, Any], width: int, height: int
) -> tuple[PixelRect, bool]:
    """Return (rect, whole_page) for a bbox on a width x height image."""
    if not is_valid_bbox(bbox) or _is_full_page_fallback(bbox):
        return PixelRect(0, 0, width, height), True
    x_min, y_min, x_max, y_max = bbox
    left, right = _axis_range(float(x_min), float(x_max), width)
    top, bottom = _axis_range(float(y_min), float(y_max), height)
    return PixelRect(left, top, right, bottom), False


def _png_safe(img: Image.Image) -> Image.Image:
    """Convert to a mode that PNG can hold and LANCZOS can resample."""
    if img.mode in _KEEP_MODES:
        return img
    if img.mode in ("P", "PA") and "transparency" in img.info:
        return img.convert("RGBA")
    if img.mode == "1":
        return img.convert("L")
    return img.convert("RGB")


def _scale_to_limit(img: Image.Image) -> Image.Image:
    w, h = img.size
    longest = max(w, h)
    if longest <= CROP_MAX_LONG_SIDE:
        return img
    f = CROP_MAX_LONG_SIDE / longest
    if w >= h:
        new_w, new_h = CROP_MAX_LONG_SIDE, max(1, round(h * f))
    else:
        new_w, new_h = max(1, round(w * f)), CROP_MAX_LONG_SIDE
    return img.resize((new_w, new_h), Image.Resampling.LANCZOS)


def render_crop(image_bytes: bytes, bbox: tuple[Any, Any, Any, Any]) -> CropResult:
    """Crop ``image_bytes`` to ``bbox`` (or the whole page), scale, and encode as PNG.

    Raises ``PIL.UnidentifiedImageError`` / ``OSError`` when the bytes are not an image.
    """
    with Image.open(io.BytesIO(image_bytes)) as src:
        src.load()
        width, height = src.size
        rect, whole_page = compute_crop_rect(bbox, width, height)
        img = _png_safe(src)
        if not whole_page:
            img = img.crop((rect.left, rect.top, rect.right, rect.bottom))
        img = _scale_to_limit(img)
        out = io.BytesIO()
        img.save(out, format="PNG")
        return CropResult(
            png=out.getvalue(),
            width=img.size[0],
            height=img.size[1],
            rect=rect,
            whole_page=whole_page,
        )
