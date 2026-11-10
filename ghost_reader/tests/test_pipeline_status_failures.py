"""Properties 11 and 19: proposed-only rows and reader failures through read_page."""
import builtins
import json
import sqlite3
from io import BytesIO

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from PIL import Image

import ghost_reader.pipeline as pipeline
from ghost_reader import FakeReader, RegisterSchema, read_page
from ghost_reader.errors import ConfigError, ImageError, ReadError
from ghost_reader.models import ProposedRow, ReadResult
from ghost_reader.readers.base import RawCell, RawPage, RawRow
from ghost_reader.schema import Column, ColumnType
from tests.strategies import _JUNK_STATUS, non_image_bytes, raw_bboxes, raw_box_2d, raw_cells

SCHEMA = RegisterSchema(
    name="status_failures",
    columns=[
        Column(name="date", type=ColumnType.DATE),
        Column(name="customer", type=ColumnType.TEXT),
        Column(name="amount", type=ColumnType.INTEGER_MONEY),
        Column(name="type", type=ColumnType.ENUM, values=["udhaar", "jama"]),
    ],
)
COLUMNS = [c.name for c in SCHEMA.columns]


def _jpeg() -> bytes:
    out = BytesIO()
    Image.new("RGB", (16, 16), (200, 200, 200)).save(out, format="JPEG")
    return out.getvalue()


IMAGE = _jpeg()


def _to_raw(c) -> RawCell:
    return RawCell() if c is None else RawCell(text=c.text, confidence=c.confidence)


_cell = raw_cells().map(_to_raw)
_status = st.one_of(
    _JUNK_STATUS, st.sampled_from(["confirmed", "rejected", "CONFIRMED", "Rejected"]), st.integers()
)


@st.composite
def _row(draw: st.DrawFn) -> RawRow:
    return RawRow(
        cells={name: draw(_cell) for name in COLUMNS},
        box_2d=draw(raw_box_2d()),
        bbox=draw(st.none() | raw_bboxes()),
        status=draw(_status),
    )


@st.composite
def _pages(draw: st.DrawFn, max_rows: int = 100) -> RawPage:
    rows = draw(st.lists(_row(), min_size=0, max_size=max_rows))
    return RawPage(rows=rows, written_total=draw(st.none() | _cell))


def _plain_page(n: int) -> RawPage:
    row = RawRow(cells={"customer": RawCell(text="Ali", confidence="high")})
    return RawPage(rows=[row] * n)


# Feature: ghost-reader, Property 11: A page read only produces proposed rows
@given(_pages())
@settings(max_examples=100, deadline=None)
def test_property_11_only_proposed_rows(page: RawPage) -> None:
    """**Validates: Requirements 3.9, 8.1, 8.2, 8.3, 15.4**"""
    result = read_page(IMAGE, SCHEMA, FakeReader(page))
    assert len(result.rows) == len(page.rows)
    if not page.rows:
        assert result.rows == []
    for row in result.rows:
        assert isinstance(row, ProposedRow)
        assert row.status == "proposed"
    data = json.loads(result.model_dump_json())
    assert all(r["status"] == "proposed" for r in data["rows"])
    assert '"status":"confirmed"' not in result.model_dump_json().replace(" ", "")
    assert '"status":"rejected"' not in result.model_dump_json().replace(" ", "")
    assert all(r.status == "proposed" for r in ReadResult.model_validate_json(result.model_dump_json()).rows)


# Feature: ghost-reader, Property 11: the pipeline module exposes no confirm/reject operation
def test_property_11_pipeline_exposes_no_confirm_operation() -> None:
    """**Validates: Requirements 8.1, 8.2, 8.3**"""
    public = [n for n in dir(pipeline) if not n.startswith("_")]
    assert not [n for n in public if "confirm" in n.lower() or "reject" in n.lower()]


# Feature: ghost-reader, Property 11: read_page performs no database or file writes
@given(_pages(max_rows=20))
@settings(max_examples=100, deadline=None)
def test_property_11_no_database_or_file_io(page: RawPage) -> None:
    """**Validates: Requirements 8.7, 3.9**"""
    real_open = builtins.open
    real_connect = sqlite3.connect

    def boom(*args: object, **kwargs: object) -> None:
        raise AssertionError("read_page must not touch files or databases")

    builtins.open = boom  # type: ignore[assignment]
    sqlite3.connect = boom  # type: ignore[assignment]
    try:
        result = read_page(IMAGE, SCHEMA, FakeReader(page))
    finally:
        builtins.open = real_open
        sqlite3.connect = real_connect
    assert all(r.status == "proposed" for r in result.rows)


_READ_ERRORS = [
    ReadError("boom", kind=k)
    for k in ("timeout", "rate_limit", "authentication", "network", "invalid_response", "busy", "model_unavailable")
]
_ANY_ERROR = st.one_of(
    st.sampled_from(_READ_ERRORS),
    st.just(ConfigError("no key")),
    st.sampled_from([Exception("x"), RuntimeError("y"), ValueError("z"), KeyError("k")]),
)


# Feature: ghost-reader, Property 19: Reader failures never yield a partial result
@given(_ANY_ERROR)
@settings(max_examples=100, deadline=None)
def test_property_19_reader_failure_propagates_exactly(err: Exception) -> None:
    """**Validates: Requirements 10.6, 15.4**"""
    reader = FakeReader(error=err)
    result = None
    with pytest.raises(type(err)) as info:
        result = read_page(IMAGE, SCHEMA, reader)
    assert info.value is err
    assert result is None
    assert reader.calls == 1


def test_property_19_each_read_error_kind_keeps_its_kind() -> None:
    """**Validates: Requirements 10.6**"""
    for err in _READ_ERRORS:
        with pytest.raises(ReadError) as info:
            read_page(IMAGE, SCHEMA, FakeReader(_plain_page(3), error=err))
        assert info.value is err
        assert info.value.kind == err.kind


# Feature: ghost-reader, Property 19: image errors stop before the reader is called
@given(non_image_bytes())
@settings(max_examples=100, deadline=None)
def test_property_19_bad_image_never_reaches_reader(data: bytes) -> None:
    """**Validates: Requirements 10.6, 15.4**"""
    reader = FakeReader(_plain_page(2))
    with pytest.raises(ImageError):
        read_page(data, SCHEMA, reader)
    assert reader.calls == 0


# Feature: ghost-reader, Property 19: more than 200 rows is a failure, not a truncated result
@given(st.integers(201, 260))
@settings(max_examples=100, deadline=None)
def test_property_19_too_many_rows_raises(n: int) -> None:
    """**Validates: Requirements 10.6, 15.4**"""
    reader = FakeReader(_plain_page(n))
    result = None
    with pytest.raises(ReadError) as info:
        result = read_page(IMAGE, SCHEMA, reader)
    assert info.value.kind == "too_many_rows"
    assert result is None
    assert reader.calls == 1


def test_property_19_exactly_200_rows_is_accepted() -> None:
    """**Validates: Requirements 10.6**"""
    result = read_page(IMAGE, SCHEMA, FakeReader(_plain_page(200)))
    assert len(result.rows) == 200
