"""Property 17: ReadResult JSON round-trip."""

from hypothesis import given, settings
from hypothesis import strategies as st

from ghost_reader.models import BBox, Cell, ProposedRow, ReadResult
from tests.strategies import read_results


# Feature: ghost-reader, Property 17: ReadResult JSON round-trip
# **Validates: Requirements 10.4, 15.7**
@settings(max_examples=200, deadline=None)
@given(read_results())
def test_read_result_json_round_trip(r: ReadResult) -> None:
    dumped = r.model_dump_json()
    back = ReadResult.model_validate_json(dumped)
    assert back == r
    assert back.model_dump_json() == dumped
    for row_a, row_b in zip(r.rows, back.rows, strict=True):
        assert row_a.bbox.model_dump() == row_b.bbox.model_dump()
        for name, cell in row_a.cells.items():
            other = row_b.cells[name]
            assert type(other.value) is type(cell.value)
            assert other.value == cell.value
            assert other.raw_text == cell.raw_text


# Feature: ghost-reader, Property 17: ReadResult JSON round-trip
# **Validates: Requirements 10.4, 15.7**
@settings(max_examples=100, deadline=None)
@given(st.integers(0, 999_999_999_999), st.sampled_from(["۱۲۳۴۵", "نومبر", "علی کا ادھار", "٠١٢٣"]))
def test_unicode_and_int_paisa_survive(paisa: int, urdu: str) -> None:
    bbox = BBox(x_min=0.1, y_min=1 / 3, x_max=0.5, y_max=5e-324 + 0.5)
    row = ProposedRow(
        line_number=1,
        cells={
            "رقم": Cell(value=paisa, confidence="high", unclear=False, raw_text=urdu),
            "نام": Cell(value=urdu, confidence="medium", unclear=False),
            "تاریخ": Cell(value=None, confidence="low", unclear=True, raw_text=urdu),
        },
        bbox=bbox,
        warnings=[urdu],
    )
    r = ReadResult(schema_name=urdu, rows=[row], warnings=[urdu], model="gemini-x")
    back = ReadResult.model_validate_json(r.model_dump_json())
    assert back == r
    cells = back.rows[0].cells
    assert type(cells["رقم"].value) is int and cells["رقم"].value == paisa
    assert cells["نام"].value == urdu and cells["تاریخ"].raw_text == urdu
    assert back.rows[0].bbox.y_min == 1 / 3 and back.rows[0].warnings == [urdu]
