import math

from ghost_reader.boxes import box_2d_to_bbox, sanitise_bbox


def test_box_2d_reorders_and_scales():
    assert box_2d_to_bbox([100, 200, 300, 400]) == {
        "x_min": 0.2, "y_min": 0.1, "x_max": 0.4, "y_max": 0.3,
    }


def test_box_2d_rejects_bad_input():
    for bad in (None, "abcd", [1, 2, 3], [1, 2, 3, True], [1, 2, 3, math.nan],
                [1, 2, 3, math.inf], [1, 2, 3, "4"], 5):
        assert box_2d_to_bbox(bad) is None


def test_box_2d_out_of_range_then_sanitised():
    raw = box_2d_to_bbox([-50, 0, 1200, 1000])
    assert raw is not None and raw["y_min"] == -0.05 and raw["y_max"] == 1.2
    box, known = sanitise_bbox(raw)
    assert known and (box.y_min, box.y_max) == (0.0, 1.0)


def test_sanitise_swaps_after_clamp_and_falls_back():
    box, known = sanitise_bbox([0.8, 0.9, 0.2, 0.1])
    assert known and (box.x_min, box.y_min, box.x_max, box.y_max) == (0.2, 0.1, 0.8, 0.9)
    for bad in (None, [0, 0, 1], {"x_min": 0}, [0, 0, 1, math.nan], [0, 0, 1, False]):
        box, known = sanitise_bbox(bad)
        assert not known and (box.x_min, box.y_min, box.x_max, box.y_max) == (0, 0, 1, 1)
