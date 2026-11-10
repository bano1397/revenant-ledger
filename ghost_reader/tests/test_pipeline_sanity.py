"""Sanity tests for pipeline.read_page (dedicated tests are 8.5-8.7)."""

from io import BytesIO

import pytest
from PIL import Image

from ghost_reader import FakeReader, RegisterSchema, read_page
from ghost_reader.errors import ImageError, ReadError
from ghost_reader.readers.base import RawCell, RawPage, RawRow
from ghost_reader.schema import Column, ColumnType

SCHEMA = RegisterSchema(
    name="t",
    columns=[
        Column(name="customer", type=ColumnType.TEXT),
        Column(name="amount", type=ColumnType.INTEGER_MONEY),
    ],
)


def _png() -> bytes:
    out = BytesIO()
    Image.new("RGB", (4, 4)).save(out, format="PNG")
    return out.getvalue()


def _row(name: str, amount: str | None, **kw: object) -> RawRow:
    cells = {"customer": RawCell(text=name, confidence="high")}
    if amount is not None:
        cells["amount"] = RawCell(text=amount, confidence="high")
    return RawRow(cells=cells, **kw)


def test_orders_rows_and_builds_result() -> None:
    page = RawPage(
        rows=[
            _row("b", "200", box_2d=[500, 0, 600, 1000], status="confirmed"),
            _row("a", "100", box_2d=[100, 0, 200, 1000]),
            _row("c", None, box_2d="junk", bbox={"x_min": 0, "y_min": 0, "x_max": 1, "y_max": 0.01}),
        ],
        written_total=RawCell(text="300"),
    )
    reader = FakeReader(page, model="m1")
    result = read_page(_png(), SCHEMA, reader)
    assert [r.cells["customer"].value for r in result.rows] == ["c", "a", "b"]
    assert [r.line_number for r in result.rows] == [1, 2, 3]
    assert all(r.status == "proposed" for r in result.rows)
    assert result.rows[0].warnings == ["line location unknown"]
    assert result.rows[0].cells["amount"].unclear
    assert result.arithmetic is not None and not result.arithmetic.mismatch
    assert result.arithmetic.excluded_row_count == 1
    assert result.model == "m1"


def test_empty_page_warns() -> None:
    result = read_page(_png(), SCHEMA, FakeReader(RawPage(rows=[])))
    assert "no rows were found" in result.warnings
    assert result.model is None


def test_image_error_before_reader() -> None:
    reader = FakeReader(RawPage(rows=[]))
    with pytest.raises(ImageError):
        read_page(b"", SCHEMA, reader)
    assert reader.calls == 0


def test_reader_error_propagates() -> None:
    with pytest.raises(ReadError):
        read_page(_png(), SCHEMA, FakeReader(error=ReadError("x", kind="timeout")))


def test_too_many_rows() -> None:
    rows = [_row("a", "1") for _ in range(201)]
    with pytest.raises(ReadError) as e:
        read_page(_png(), SCHEMA, FakeReader(RawPage(rows=rows)))
    assert e.value.kind == "too_many_rows"


def test_model_ignored_when_too_long() -> None:
    result = read_page(_png(), SCHEMA, FakeReader(RawPage(rows=[]), model="x" * 101))
    assert result.model is None
