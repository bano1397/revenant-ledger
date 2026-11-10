"""Property 4 (PBT-PR-3): crop geometry always yields a valid rectangle.

**Validates: Requirements 2.7, 2.8, 2.9, 2.10**
"""

from __future__ import annotations

import io
import math

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from PIL import Image

from app.services.cropping import (
    CROP_MAX_LONG_SIDE,
    compute_crop_rect,
    render_crop,
)

FULL_PAGE = (0.0, 0.0, 1.0, 1.0)


# --- generators (local to this file) ---------------------------------------
def image_sizes() -> st.SearchStrategy[tuple[int, int]]:
    dim = st.one_of(st.integers(1, 64), st.integers(1, 4000))
    return st.tuples(dim, dim)


_unit = st.floats(min_value=0.0, max_value=1.0, allow_nan=False)
_weird = st.one_of(
    st.just(math.nan),
    st.just(math.inf),
    st.just(-math.inf),
    st.booleans(),
    st.floats(min_value=-5, max_value=5),
    st.integers(-2, 2),
)


@st.composite
def valid_bboxes(draw):
    xs = sorted([draw(_unit), draw(_unit)])
    ys = sorted([draw(_unit), draw(_unit)])
    return (xs[0], ys[0], xs[1], ys[1])


@st.composite
def bboxes(draw):
    kind = draw(st.sampled_from(["valid", "valid", "inverted", "range", "weird", "full"]))
    if kind == "valid":
        return draw(valid_bboxes())
    if kind == "full":
        return FULL_PAGE
    if kind == "inverted":
        a, b = draw(_unit), draw(_unit)
        c, d = draw(_unit), draw(_unit)
        return (max(a, b), max(c, d), min(a, b), min(c, d))
    if kind == "range":
        return tuple(draw(st.floats(min_value=-3, max_value=3, allow_nan=False)) for _ in range(4))
    return tuple(draw(st.one_of(_unit, _weird)) for _ in range(4))


def _is_valid(b) -> bool:
    """Independent oracle for a valid box."""
    for v in b:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return False
        if not math.isfinite(v) or v < 0 or v > 1:
            return False
    return b[0] <= b[2] and b[1] <= b[3]


# --- geometry property ------------------------------------------------------
@given(size=image_sizes(), bbox=bboxes())
@settings(max_examples=300, deadline=None)
def test_crop_rect_geometry(size, bbox):
    w, h = size
    rect, whole = compute_crop_rect(bbox, w, h)

    assert 0 <= rect.left < rect.right <= w
    assert 0 <= rect.top < rect.bottom <= h
    assert rect.right - rect.left >= max(1, min(32, w))
    assert rect.bottom - rect.top >= max(1, min(32, h))

    if not _is_valid(bbox) or tuple(bbox) == FULL_PAGE:
        assert whole is True
        assert (rect.left, rect.top, rect.right, rect.bottom) == (0, 0, w, h)
    else:
        assert whole is False
        x_min, y_min, x_max, y_max = bbox
        assert rect.left <= math.floor(x_min * w)
        assert rect.right >= math.ceil(x_max * w)
        assert rect.top <= math.floor(y_min * h)
        assert rect.bottom >= math.ceil(y_max * h)


# --- render property --------------------------------------------------------
def _png(size: tuple[int, int], mode: str = "RGB") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size, "white" if mode != "CMYK" else (0, 0, 0, 0)).save(buf, "PNG" if mode != "CMYK" else "TIFF")
    return buf.getvalue()


_RENDER_SIZES = [(1, 1), (40, 25), (800, 600), (2000, 500), (500, 2400)]
_IMAGES = {s: _png(s) for s in _RENDER_SIZES}


@given(size=st.sampled_from(_RENDER_SIZES), bbox=bboxes())
@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
def test_render_crop_long_side_and_png(size, bbox):
    result = render_crop(_IMAGES[size], bbox)
    rect = result.rect
    src_long = max(rect.right - rect.left, rect.bottom - rect.top)

    assert max(result.width, result.height) <= CROP_MAX_LONG_SIDE
    if src_long > CROP_MAX_LONG_SIDE:
        assert max(result.width, result.height) == CROP_MAX_LONG_SIDE
    else:
        assert (result.width, result.height) == (
            rect.right - rect.left,
            rect.bottom - rect.top,
        )

    with Image.open(io.BytesIO(result.png)) as decoded:
        assert decoded.format == "PNG"
        assert decoded.size == (result.width, result.height)


# --- examples ---------------------------------------------------------------
def test_cmyk_image_renders_as_png():
    result = render_crop(_png((100, 80), "CMYK"), (0.1, 0.1, 0.5, 0.5))
    with Image.open(io.BytesIO(result.png)) as decoded:
        assert decoded.format == "PNG"
        assert decoded.mode in ("RGB", "L")


def test_one_by_one_image():
    result = render_crop(_png((1, 1)), (0.2, 0.2, 0.4, 0.4))
    assert (result.width, result.height) == (1, 1)
    rect, _ = compute_crop_rect((0.2, 0.2, 0.4, 0.4), 1, 1)
    assert (rect.left, rect.top, rect.right, rect.bottom) == (0, 0, 1, 1)
