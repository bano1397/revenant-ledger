"""Properties 10 and 26: row ordering and bounding box ranges through read_page."""

import math
from io import BytesIO

from hypothesis import given, settings
from PIL import Image

from ghost_reader import FakeReader, RegisterSchema, read_page
from ghost_reader.boxes import box_2d_to_bbox, sanitise_bbox
from ghost_reader.models import ReadResult
from ghost_reader.readers.base import RawCell, RawPage, RawRow
from ghost_reader.schema import Column, ColumnType
from tests.strategies import raw_pages

SCHEMA = RegisterSchema(name="boxes", columns=[Column(name="customer", type=ColumnType.TEXT)])
FULL_PAGE = {"x_min": 0.0, "y_min": 0.0, "x_max": 1.0, "y_max": 1.0}
LOCATION_UNKNOWN = "line location unknown"


def _jpeg() -> bytes:
    out = BytesIO()
    Image.new("RGB", (16, 16), (200, 200, 200)).save(out, format="JPEG")
    return out.getvalue()


IMAGE = _jpeg()


def _tagged(page: RawPage) -> RawPage:
    """Give each row a unique customer text so output rows map back to reader order."""
    rows = [
        RawRow(
            cells={"customer": RawCell(text=f"r{i}", confidence="high")},
            box_2d=r.box_2d,
            bbox=r.bbox,
            status=r.status,
        )
        for i, r in enumerate(page.rows)
    ]
    return RawPage(rows=rows, written_total=None)


def _oracle(raw: RawRow) -> tuple[object, bool]:
    """Independent location rule: box_2d wins when present, never falling back to bbox."""
    if raw.box_2d is not None:
        return sanitise_bbox(box_2d_to_bbox(raw.box_2d))
    return sanitise_bbox(raw.bbox)


def _read(page: RawPage) -> tuple[RawPage, ReadResult]:
    tagged = _tagged(page)
    return tagged, read_page(IMAGE, SCHEMA, FakeReader(tagged))


# Feature: ghost-reader, Property 26: Bounding boxes stay within 0..1 for arbitrary box_2d input
@given(raw_pages(columns=["customer"]))
@settings(max_examples=200, deadline=None)
def test_property_26_boxes_within_unit_square(page: RawPage) -> None:
    """**Validates: Requirements 7.2, 7.6, 7.7, 10.5, 15.2**"""
    tagged, result = _read(page)
    assert len(result.rows) == len(tagged.rows)
    for row in result.rows:
        b = row.bbox
        coords = (b.x_min, b.y_min, b.x_max, b.y_max)
        assert all(math.isfinite(c) and 0.0 <= c <= 1.0 for c in coords)
        assert b.x_min <= b.x_max
        assert b.y_min <= b.y_max
    # Exactly one bbox per row survives a JSON round trip.
    assert ReadResult.model_validate_json(result.model_dump_json()) == result

    for row in result.rows:
        raw = tagged.rows[int(row.cells["customer"].value[1:])]
        expected, known = _oracle(raw)
        assert row.bbox == expected
        if known:
            assert LOCATION_UNKNOWN not in row.warnings
        else:
            assert row.bbox.model_dump() == FULL_PAGE
            assert row.warnings.count(LOCATION_UNKNOWN) == 1
            assert row.warnings == [LOCATION_UNKNOWN]


# Feature: ghost-reader, Property 26: malformed box_2d does not fall back to a valid bbox
@given(raw_pages(columns=["customer"]))
@settings(max_examples=100, deadline=None)
def test_property_26_malformed_box_2d_ignores_bbox(page: RawPage) -> None:
    """**Validates: Requirements 7.6, 7.7, 15.2**"""
    good_bbox = {"x_min": 0.1, "y_min": 0.2, "x_max": 0.3, "y_max": 0.4}
    rows = [
        RawRow(cells=r.cells, box_2d=r.box_2d, bbox=good_bbox, status=r.status) for r in _tagged(page).rows
    ]
    result = read_page(IMAGE, SCHEMA, FakeReader(RawPage(rows=rows)))
    by_tag = {row.cells["customer"].value: row for row in result.rows}
    for i, raw in enumerate(rows):
        row = by_tag[f"r{i}"]
        if raw.box_2d is not None and box_2d_to_bbox(raw.box_2d) is None:
            assert row.bbox.model_dump() == FULL_PAGE
            assert row.warnings == [LOCATION_UNKNOWN]
        elif raw.box_2d is None:
            assert row.bbox.model_dump() == {"x_min": 0.1, "y_min": 0.2, "x_max": 0.3, "y_max": 0.4}


# Feature: ghost-reader, Property 10: Rows are ordered by sanitised y_min and numbered from 1
@given(raw_pages(columns=["customer"]))
@settings(max_examples=200, deadline=None)
def test_property_10_rows_ordered_and_numbered(page: RawPage) -> None:
    """**Validates: Requirements 7.1, 7.2, 7.3, 7.4, 7.5, 7.8, 15.2**"""
    tagged, result = _read(page)
    n = len(tagged.rows)
    assert n <= 200
    assert [r.line_number for r in result.rows] == list(range(1, n + 1))

    # Stable sort of reader order by sanitised y_min.
    expected_order = sorted(range(n), key=lambda i: _oracle(tagged.rows[i])[0].y_min)
    actual_order = [int(r.cells["customer"].value[1:]) for r in result.rows]
    assert actual_order == expected_order
    y_mins = [r.bbox.y_min for r in result.rows]
    assert y_mins == sorted(y_mins)
