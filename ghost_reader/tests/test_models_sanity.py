import pytest
from pydantic import ValidationError

from ghost_reader.models import (
    ArithmeticFlag,
    BBox,
    Cell,
    ProposedRow,
    ReadResult,
    validate_cell_for_column,
)
from ghost_reader.schema import Column

BOX = BBox(x_min=0, y_min=0.1, x_max=1, y_max=0.2)


def row(n: int) -> ProposedRow:
    return ProposedRow(line_number=n, cells={}, bbox=BOX)


def test_bbox_rules():
    with pytest.raises(ValidationError):
        BBox(x_min=0.5, y_min=0, x_max=0.4, y_max=1)
    with pytest.raises(ValidationError):
        BBox(x_min=float("nan"), y_min=0, x_max=1, y_max=1)
    with pytest.raises(ValidationError):
        BBox(x_min=0, y_min=0, x_max=1.1, y_max=1)


def test_cell_invariants_and_float_rejection():
    assert Cell(value=125000, confidence="high", unclear=False).value == 125000
    with pytest.raises(ValidationError):
        Cell(value=None, confidence="low", unclear=False)
    with pytest.raises(ValidationError):
        Cell(value=None, confidence="high", unclear=True)
    with pytest.raises(ValidationError):
        Cell(value=1250.0, confidence="high", unclear=False)
    with pytest.raises(ValidationError):
        Cell.model_validate_json('{"value": 1250.0, "confidence": "high", "unclear": false}')
    assert Cell.model_validate_json('{"value": 1250, "confidence": "high", "unclear": false}').value == 1250


def test_arithmetic_flag():
    ArithmeticFlag(mismatch=True, computed_total_paisa=100, written_total_paisa=300,
                   difference_paisa=200, excluded_row_count=0)
    with pytest.raises(ValidationError):
        ArithmeticFlag(mismatch=False, computed_total_paisa=100, written_total_paisa=300,
                       difference_paisa=200, excluded_row_count=0)


def test_read_result_line_numbers_and_frozen():
    ReadResult(schema_name="s", rows=[row(1), row(2)])
    with pytest.raises(ValidationError):
        ReadResult(schema_name="s", rows=[row(2), row(1)])
    with pytest.raises(ValidationError):
        ReadResult(schema_name="s", rows=[], model="")
    r = ReadResult(schema_name="s", rows=[])
    with pytest.raises(ValidationError):
        r.schema_name = "x"


def test_validate_cell_for_column():
    ok = Cell(value="2024-11-12", confidence="high", unclear=False)
    validate_cell_for_column(ok, Column(name="d", type="date"))
    bad_date = Cell(value="12/11/2024", confidence="high", unclear=False)
    with pytest.raises(ValueError, match="'d'"):
        validate_cell_for_column(bad_date, Column(name="d", type="date"))
    with pytest.raises(ValueError, match="'amt'"):
        validate_cell_for_column(ok, Column(name="amt", type="integer_money"))
    enum = Column(name="t", type="enum", values=["udhaar", "jama"])
    with pytest.raises(ValueError, match="'t'"):
        validate_cell_for_column(Cell(value="x", confidence="high", unclear=False), enum)
    validate_cell_for_column(Cell(value="jama", confidence="high", unclear=False), enum)
    with pytest.raises(ValueError, match="'n'"):
        validate_cell_for_column(Cell(value=5, confidence="high", unclear=False), Column(name="n", type="text"))
