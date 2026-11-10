import math

from hypothesis import given, strategies as st

from ghost_reader.boxes import box_2d_to_bbox, sanitise_bbox
from ghost_reader.models import BBox
from strategies import _junk_box_2d, raw_box_2d


def test_axis_order():
    assert box_2d_to_bbox([100, 200, 300, 400]) == {
        "x_min": 0.2, "y_min": 0.1, "x_max": 0.4, "y_max": 0.3}


def test_full_page():
    assert box_2d_to_bbox([0, 0, 1000, 1000]) == {
        "x_min": 0.0, "y_min": 0.0, "x_max": 1.0, "y_max": 1.0}


def test_tuple_accepted():
    assert box_2d_to_bbox((100, 200, 300, 400)) is not None


def test_junk_gives_none():
    for bad in ([1, 2, 3], [1, 2, 3, 4, 5], None, "1234", [1, 2, 3, math.nan],
                [1, 2, 3, math.inf], [1, 2, 3, -math.inf], [1, 2, 3, True],
                {"a": 1}, [[1], 2, 3, 4], [1, 2, 3, "4"]):
        assert box_2d_to_bbox(bad) is None


def test_out_of_range_not_clamped_then_sanitised():
    box = box_2d_to_bbox([-50, 0, 1200, 1000])
    assert box["y_min"] == -0.05 and box["y_max"] == 1.2
    bbox, known = sanitise_bbox(box)
    assert known and bbox.y_min == 0.0 and bbox.y_max == 1.0


def test_inverted_is_swapped_by_sanitise():
    box = box_2d_to_bbox([800, 700, 200, 100])
    bbox, known = sanitise_bbox(box)
    assert known
    assert (bbox.y_min, bbox.y_max) == (0.2, 0.8)
    assert (bbox.x_min, bbox.x_max) == (0.1, 0.7)


# Feature: ghost-reader, Property 25
# **Validates: Requirements 7.2, 7.6, 7.7, 7.9, 7.10, 7.11, 15.11, 15.12**
@given(st.lists(st.integers(0, 1000), min_size=4, max_size=4))
def test_valid_ints_reorder_correctly(v):
    out = box_2d_to_bbox(v)
    assert out == {"x_min": v[1] / 1000, "y_min": v[0] / 1000,
                   "x_max": v[3] / 1000, "y_max": v[2] / 1000}
    assert all(0 <= x <= 1 for x in out.values())


# Feature: ghost-reader, Property 25
# **Validates: Requirements 7.9, 7.10, 7.11, 15.11, 15.12**
@given(_junk_box_2d())
def test_junk_returns_none(raw):
    assert box_2d_to_bbox(raw) is None


# Feature: ghost-reader, Property 25
# **Validates: Requirements 7.2, 7.6, 7.7, 7.9, 7.10, 7.11**
@given(raw_box_2d())
def test_compose_always_valid_bbox(raw):
    converted = box_2d_to_bbox(raw)
    bbox, known = sanitise_bbox(converted)
    assert isinstance(bbox, BBox)
    assert 0 <= bbox.x_min <= bbox.x_max <= 1
    assert 0 <= bbox.y_min <= bbox.y_max <= 1
    if converted is None:
        assert known is False
        assert (bbox.x_min, bbox.y_min, bbox.x_max, bbox.y_max) == (0.0, 0.0, 1.0, 1.0)
    else:
        assert known is True
