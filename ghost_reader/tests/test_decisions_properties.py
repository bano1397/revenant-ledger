"""Property tests for the human decision API.

# Feature: ghost-reader, Property 14: Human decisions follow the proposed-only state machine
**Validates: Requirements 8.4, 8.5, 8.6**
"""
from __future__ import annotations

import builtins
import sqlite3
from unittest import mock

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ghost_reader import BBox, Cell, CellInput, ProposedRow, decide
from ghost_reader.errors import DecisionError
from ghost_reader.schema import Column, ColumnType, RegisterSchema

_ENUM_VALUES = ["udhaar", "jama", "نقد"]


@st.composite
def schemas(draw: st.DrawFn) -> RegisterSchema:
    types = draw(st.lists(st.sampled_from(list(ColumnType)), min_size=1, max_size=7))
    seen_money = False
    cols = []
    for i, t in enumerate(types):
        if t is ColumnType.INTEGER_MONEY:
            if seen_money:
                t = ColumnType.TEXT  # schema allows several money columns only with total_of
            seen_money = True
        vals = _ENUM_VALUES if t is ColumnType.ENUM else None
        cols.append(Column(name=f"col{i}", type=t, values=vals))
    return RegisterSchema(name="t", columns=cols)


def _good(col: Column) -> st.SearchStrategy:
    if col.type is ColumnType.TEXT:
        return st.text(st.characters(blacklist_categories=("Cs", "Cc", "Zs", "Zl", "Zp")), min_size=1, max_size=15)
    if col.type is ColumnType.DATE:
        return st.dates().map(lambda d: d.isoformat()).filter(lambda s: len(s) == 10)
    if col.type is ColumnType.INTEGER_MONEY:
        return st.integers(0, 999_999_999_999)
    return st.sampled_from(_ENUM_VALUES)


def _bad(col: Column) -> st.SearchStrategy:
    common = [None, True, False, 1.5, CellInput(value="x", unclear=True), CellInput(value=None)]
    if col.type is ColumnType.TEXT:
        extra = ["", "   ", "\t\n", 7]
    elif col.type is ColumnType.DATE:
        extra = ["2024-02-31", "12-11-2024", "2024-1-1", "", 20240101]
    elif col.type is ColumnType.INTEGER_MONEY:
        extra = ["100", -1, 10**12, "", 12.0]
    else:
        extra = ["zzz", "", "UDHAAR", 3]
    return st.sampled_from(common + extra)


_MISSING = object()


@st.composite
def proposed_rows(draw: st.DrawFn, schema: RegisterSchema) -> ProposedRow:
    cells = {}
    for col in schema.columns:
        if draw(st.booleans()):
            cells[col.name] = Cell(value=None, confidence="low", unclear=True)
        else:
            v = draw(_good(col))
            cells[col.name] = Cell(value=v, confidence=draw(st.sampled_from(["high", "medium", "low"])), unclear=False,
                                   raw_text=draw(st.one_of(st.none(), st.text(max_size=5))))
    x0, y0 = draw(st.floats(0, 0.5)), draw(st.floats(0, 0.5))
    bbox = BBox(x_min=x0, y_min=y0, x_max=x0 + 0.25, y_max=y0 + 0.25)
    warnings = draw(st.lists(st.text(min_size=1, max_size=20), max_size=3))
    return ProposedRow(line_number=draw(st.integers(1, 200)), cells=cells, bbox=bbox, warnings=warnings)


@st.composite
def schema_and_row(draw: st.DrawFn):
    schema = draw(schemas())
    return schema, draw(proposed_rows(schema))


@st.composite
def valid_inputs(draw: st.DrawFn, schema: RegisterSchema) -> dict:
    out = {}
    for col in schema.columns:
        v = draw(_good(col))
        out[col.name] = CellInput(value=v) if draw(st.booleans()) else v
    return out


@settings(max_examples=100)
@given(schema_and_row())
def test_reject_returns_new_rejected_row(data):
    schema, row = data
    before = row.model_dump()
    out = decide(row, "reject", schema)
    assert out is not row
    assert out.status == "rejected"
    assert (out.line_number, out.bbox, out.cells, out.warnings) == (row.line_number, row.bbox, row.cells, row.warnings)
    assert row.model_dump() == before and row.status == "proposed"


@settings(max_examples=100)
@given(st.data())
def test_confirm_valid_cells_returns_new_confirmed_row(data):
    schema, row = data.draw(schema_and_row())
    supplied = data.draw(valid_inputs(schema))
    before = row.model_dump()
    out = decide(row, "confirm", schema, supplied)
    assert out is not row and out.status == "confirmed"
    assert list(out.cells) == [c.name for c in schema.columns]
    for name, cell in out.cells.items():
        raw = supplied[name]
        expected = raw.value if isinstance(raw, CellInput) else raw
        assert cell.value == expected
        assert cell.confidence == "high" and cell.unclear is False
    assert (out.line_number, out.bbox, out.warnings) == (row.line_number, row.bbox, row.warnings)
    assert row.model_dump() == before and row.status == "proposed"


@settings(max_examples=150)
@given(st.data())
def test_confirm_with_bad_cells_lists_every_offender(data):
    schema, row = data.draw(schema_and_row())
    supplied: dict = {}
    oracle: set[str] = set()
    for col in schema.columns:
        kind = data.draw(st.sampled_from(["good", "bad", "missing"]))
        if kind == "good":
            supplied[col.name] = data.draw(_good(col))
        elif kind == "bad":
            supplied[col.name] = data.draw(_bad(col))
            oracle.add(col.name)
        else:
            oracle.add(col.name)
    if data.draw(st.booleans()):
        supplied["unknown_extra"] = data.draw(_good(schema.columns[0]))
        oracle.add("unknown_extra")
    if not oracle:
        return
    before = row.model_dump()
    with pytest.raises(DecisionError) as e:
        decide(row, "confirm", schema, supplied)
    assert set(e.value.fields) == oracle
    assert len(e.value.fields) == len(set(e.value.fields))
    assert row.model_dump() == before and row.status == "proposed"


@settings(max_examples=100)
@given(st.data())
def test_decided_rows_cannot_be_decided_again(data):
    schema, row = data.draw(schema_and_row())
    first = data.draw(st.sampled_from(["confirm", "reject"]))
    second = data.draw(st.sampled_from(["confirm", "reject"]))
    if first == "confirm":
        decided = decide(row, "confirm", schema, data.draw(valid_inputs(schema)))
    else:
        decided = decide(row, "reject", schema)
    before = decided.model_dump()
    supplied = data.draw(st.one_of(st.none(), valid_inputs(schema)))
    with pytest.raises(DecisionError, match="already been decided"):
        decide(decided, second, schema, supplied)
    assert decided.model_dump() == before
    # a status-forced row behaves the same way
    for status in ("confirmed", "rejected"):
        with pytest.raises(DecisionError):
            decide(row.model_copy(update={"status": status}), second, schema, supplied)


@settings(max_examples=100)
@given(st.data())
def test_decide_performs_no_io(data):
    schema, row = data.draw(schema_and_row())
    supplied = data.draw(valid_inputs(schema))
    with mock.patch.object(builtins, "open", side_effect=AssertionError("open")), \
            mock.patch.object(sqlite3, "connect", side_effect=AssertionError("sqlite")):
        assert decide(row, "reject", schema).status == "rejected"
        assert decide(row, "confirm", schema, supplied).status == "confirmed"
        with pytest.raises(DecisionError):
            decide(row, "confirm", schema, {})
