"""Sanity tests for RawPage models and FakeReader."""
import pytest
from hypothesis import given

from ghost_reader.readers.base import PageReader, RawCell, RawPage, RawRow
from ghost_reader.readers.fake import FakeReader
from ghost_reader.schema import Column, ColumnType, RegisterSchema
from tests.strategies import raw_pages

SCHEMA = RegisterSchema(name="t", columns=[Column(name="customer", type=ColumnType.TEXT)])


def test_fake_reader_returns_page_and_counts() -> None:
    page = RawPage(rows=[RawRow(cells={"customer": RawCell(text="Ali")})])
    r = FakeReader(page=page)
    assert r.read(b"img", SCHEMA) is page
    assert r.read(b"img2", SCHEMA) is page
    assert r.calls == 2
    assert r.last_image == b"img2"
    assert r.last_schema is SCHEMA


def test_fake_reader_default_empty_page_and_model() -> None:
    r = FakeReader()
    assert r.read(b"", SCHEMA).rows == []
    assert r.model is None
    assert FakeReader(model="m").model == "m"


def test_fake_reader_raises_and_counts() -> None:
    r = FakeReader(error=RuntimeError("boom"))
    with pytest.raises(RuntimeError, match="boom"):
        r.read(b"x", SCHEMA)
    assert r.calls == 1


def test_fake_reader_satisfies_protocol() -> None:
    assert isinstance(FakeReader(), PageReader)


def test_raw_page_accepts_nan_junk_and_stray_status() -> None:
    row = RawRow(
        cells={"a": RawCell(text="x", confidence=float("nan"))},
        box_2d=[float("nan"), float("inf"), "x", None],
        bbox={"x_min": float("-inf")},
        status="confirmed",
    )
    assert RawPage(rows=[row]).rows[0].status == "confirmed"
    assert RawPage.model_json_schema()


@given(raw_pages(columns=["customer"]))
def test_raw_pages_strategy_builds(page: RawPage) -> None:
    assert len(page.rows) <= 8
    assert all(set(r.cells) == {"customer"} for r in page.rows)
