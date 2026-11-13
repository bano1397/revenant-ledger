"""Property 8: Cell normalisation always yields a consistent Cell."""

from hypothesis import given
from hypothesis import strategies as st

from ghost_reader.cells import normalise_cell
from ghost_reader.dates import parse_date_text
from ghost_reader.models import Cell
from ghost_reader.money import parse_money_text
from ghost_reader.schema import Column, ColumnType
from tests.strategies import FakeRawCell, columns, raw_cells

_YEARS = st.none() | st.integers(1990, 2099)
_LEVELS = {"high", "medium", "low"}


# Feature: ghost-reader, Property 8
# **Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8, 5.9**
@given(raw=raw_cells(), column=columns(), year=_YEARS)
def test_cell_normalisation_is_consistent(raw, column, year):
    cell = normalise_cell(raw, column, year)
    assert isinstance(cell, Cell)
    assert cell.confidence in _LEVELS
    assert cell.unclear == (cell.value is None)

    text = getattr(raw, "text", None)
    if cell.unclear:
        assert cell.confidence == "low"
        assert cell.raw_text == (text if isinstance(text, str) else None)

    if not isinstance(text, str):
        assert cell.value is None and cell.unclear and cell.confidence == "low"
        return

    if column.type is ColumnType.ENUM:
        key = text.strip().casefold()
        matches = {v for v in column.values if v.strip().casefold() == key and key}
        expected = text if text in column.values else (next(iter(matches)) if len(matches) == 1 else None)
        assert cell.value == expected
        if cell.value is not None:
            assert cell.raw_text == text
    elif column.type is ColumnType.INTEGER_MONEY:
        paisa = parse_money_text(text).paisa
        assert cell.value == paisa
        if paisa is not None:
            assert type(cell.value) is int
        assert not isinstance(cell.value, float)
    elif column.type is ColumnType.DATE:
        assert cell.value == parse_date_text(text, year).iso
        assert cell.unclear == (cell.value is None)
    else:
        assert (cell.value is None) == (text.strip() == "")

    if not cell.unclear:
        conf = getattr(raw, "confidence", None)
        if isinstance(conf, str) and conf in _LEVELS:
            assert cell.confidence == conf
        else:
            assert cell.confidence == "low"


@given(column=columns(), year=_YEARS, conf=st.sampled_from(["high", "medium", "low", None]))
def test_missing_reading_never_gets_default(column, year, conf):
    for raw in (None, FakeRawCell(text=None, confidence=conf)):
        cell = normalise_cell(raw, column, year)
        assert cell.value is None and cell.unclear
        assert cell.confidence == "low" and cell.raw_text is None


def test_bad_confidence_examples():
    col = Column(name="customer", type=ColumnType.TEXT)
    ok = normalise_cell(FakeRawCell("Ali", "medium"), col)
    assert (ok.value, ok.confidence, ok.unclear) == ("Ali", "medium", False)
    for bad in ("HIGH", "", None, 3, True):
        cell = normalise_cell(FakeRawCell("Ali", bad), col)
        assert (cell.value, cell.confidence, cell.unclear) == ("Ali", "low", False)


def test_default_is_never_filled():
    col = Column(name="amount", type=ColumnType.INTEGER_MONEY, default=500)
    assert normalise_cell(None, col).value is None
    assert normalise_cell(FakeRawCell("abc", "high"), col).value is None
    assert normalise_cell(FakeRawCell("-5", "high"), col).value is None
    assert normalise_cell(FakeRawCell("Rs. 1,200/-", "high"), col).value == 120000
