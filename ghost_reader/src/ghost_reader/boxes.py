"""Bounding box helpers: Gemini ``box_2d`` conversion and sanitising."""
from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from ghost_reader.models import BBox

_KEYS = ("x_min", "y_min", "x_max", "y_max")


def _is_finite_number(value: Any) -> bool:
    """True for a finite int/float that is not a bool. Never raises."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def box_2d_to_bbox(box_2d: Any) -> dict[str, float] | None:
    """Convert ``[y_min, x_min, y_max, x_max]`` (0..1000) to a 0..1 box dict.

    Returns None for anything else. No range clamping or reordering of
    inverted pairs happens here; see ``sanitise_bbox``.
    """
    try:
        if not isinstance(box_2d, (list, tuple)) or len(box_2d) != 4:
            return None
        if not all(_is_finite_number(v) for v in box_2d):
            return None
        y_min, x_min, y_max, x_max = (v / 1000 for v in box_2d)
        return {"x_min": x_min, "y_min": y_min, "x_max": x_max, "y_max": y_max}
    except Exception:  # noqa: BLE001 - contract: never raises
        return None


def _full_page() -> tuple[BBox, bool]:
    return BBox(x_min=0.0, y_min=0.0, x_max=1.0, y_max=1.0), False


def _four_numbers(raw: Any) -> list[Any] | None:
    if isinstance(raw, Mapping):
        if not all(k in raw for k in _KEYS):
            return None
        return [raw[k] for k in _KEYS]
    if isinstance(raw, (list, tuple)) and len(raw) == 4:
        return list(raw)
    return None


def sanitise_bbox(raw: Any) -> tuple[BBox, bool]:
    """Return a valid ``BBox`` and whether the location is known.

    Input is a mapping with x_min, y_min, x_max, y_max or a four-number
    sequence in that order. Bad input gives the full page and False.
    Otherwise each value is clamped to [0, 1], then inverted pairs are swapped.
    """
    try:
        values = _four_numbers(raw)
        if values is None or not all(_is_finite_number(v) for v in values):
            return _full_page()
        x_min, y_min, x_max, y_max = (min(1.0, max(0.0, float(v))) for v in values)
        if x_min > x_max:
            x_min, x_max = x_max, x_min
        if y_min > y_max:
            y_min, y_max = y_max, y_min
        return BBox(x_min=x_min, y_min=y_min, x_max=x_max, y_max=y_max), True
    except Exception:  # noqa: BLE001 - contract: never raises
        return _full_page()
