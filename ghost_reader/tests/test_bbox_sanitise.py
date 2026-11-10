# Feature: ghost-reader, Property 9: Bounding boxes are always valid
"""**Validates: Requirements 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 15.2**"""
import math
from collections.abc import Mapping

from hypothesis import given, settings
from hypothesis import strategies as st

from ghost_reader.boxes import sanitise_bbox
from ghost_reader.models import BBox
from tests.strategies import BBOX_KEYS, raw_bboxes


def _coords(raw):
    """Independent extraction: four coordinates, or None when not a usable box."""
    if isinstance(raw, Mapping):
        if any(k not in raw for k in BBOX_KEYS):
            return None
        return [raw[k] for k in BBOX_KEYS]
    if isinstance(raw, (list, tuple)) and len(raw) == 4:
        return list(raw)
    return None


def _finite(v):
    return (not isinstance(v, bool)) and isinstance(v, (int, float)) and math.isfinite(v)


def _oracle(raw):
    vals = _coords(raw)
    if vals is None or not all(_finite(v) for v in vals):
        return (0.0, 0.0, 1.0, 1.0), False
    x0, y0, x1, y1 = (0.0 if v <= 0 else 1.0 if v >= 1 else float(v) for v in vals)
    if x0 > x1:
        x0, x1 = x1, x0
    if y0 > y1:
        y0, y1 = y1, y0
    return (x0, y0, x1, y1), True


@settings(max_examples=300)
@given(raw_bboxes())
def test_bbox_always_valid_and_matches_oracle(raw):
    box, known = sanitise_bbox(raw)
    assert isinstance(box, BBox) and isinstance(known, bool)
    c = (box.x_min, box.y_min, box.x_max, box.y_max)
    assert all(math.isfinite(v) and 0.0 <= v <= 1.0 for v in c)
    assert box.x_min <= box.x_max and box.y_min <= box.y_max
    expected, expected_known = _oracle(raw)
    assert c == expected
    assert known is expected_known
    if not known:
        assert c == (0.0, 0.0, 1.0, 1.0)


@given(
    st.lists(st.floats(0.0, 1.0, allow_nan=False), min_size=4, max_size=4).map(
        lambda v: [min(v[0], v[2]), min(v[1], v[3]), max(v[0], v[2]), max(v[1], v[3])]
    ),
    st.booleans(),
)
def test_valid_ordered_box_unchanged(vals, as_mapping):
    raw = dict(zip(BBOX_KEYS, vals, strict=True)) if as_mapping else vals
    box, known = sanitise_bbox(raw)
    assert known is True
    assert (box.x_min, box.y_min, box.x_max, box.y_max) == tuple(vals)


def test_examples():
    assert sanitise_bbox([-1, 0.2, 2, 0.8])[0] == BBox(x_min=0.0, y_min=0.2, x_max=1.0, y_max=0.8)
    assert sanitise_bbox([0.9, 0.1, 0.2, 0.3]) == (BBox(x_min=0.2, y_min=0.1, x_max=0.9, y_max=0.3), True)
    # clamp then swap: 5 -> 1, -3 -> 0, so the pair becomes (0, 1)
    assert sanitise_bbox([5, 0, -3, 1])[0] == BBox(x_min=0.0, y_min=0.0, x_max=1.0, y_max=1.0)
    for bad in (None, [], [0.1, 0.2, 0.3], [True, 0, 1, 1], [float("nan"), 0, 1, 1], {"x_min": 0}):
        assert sanitise_bbox(bad) == (BBox(x_min=0.0, y_min=0.0, x_max=1.0, y_max=1.0), False)
