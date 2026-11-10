import pytest

from ghost_reader import BBox, Cell, CellInput, ProposedRow, decide, validate_schema_yaml
from ghost_reader.errors import DecisionError

SCHEMA = validate_schema_yaml(
    "name: t\ncolumns:\n"
    "  - {name: date, type: date}\n"
    "  - {name: amount, type: integer_money}\n"
    "  - {name: type, type: enum, values: [udhaar, jama]}\n"
).schema_
assert SCHEMA is not None


def _c(v):
    return Cell(value=v, confidence="high" if v is not None else "low", unclear=v is None)


def _row(**over):
    cells = {"date": _c("2024-11-12"), "amount": _c(125000), "type": _c("udhaar")}
    cells.update(over)
    return ProposedRow(line_number=2, cells=cells, bbox=BBox(x_min=0, y_min=0, x_max=1, y_max=1), warnings=["w"])


def test_reject_new_row_original_untouched():
    row = _row()
    out = decide(row, "reject", SCHEMA)
    assert out.status == "rejected" and row.status == "proposed" and out is not row


def test_confirm_defaults_to_own_cells():
    out = decide(_row(), "confirm", SCHEMA)
    assert out.status == "confirmed" and out.line_number == 2 and out.warnings == ["w"]


def test_confirm_with_edits_is_high_confidence():
    out = decide(_row(amount=_c(None)), "confirm", SCHEMA, {
        "date": CellInput(value="2024-11-13"), "amount": CellInput(value=5000), "type": CellInput(value="jama")})
    assert out.cells["amount"].value == 5000
    assert out.cells["amount"].confidence == "high" and out.cells["amount"].raw_text is None


def test_already_decided():
    with pytest.raises(DecisionError, match="already been decided"):
        decide(decide(_row(), "reject", SCHEMA), "confirm", SCHEMA)


def test_invalid_decision():
    with pytest.raises(DecisionError):
        decide(_row(), "maybe", SCHEMA)  # type: ignore[arg-type]


def test_collects_every_offending_field():
    with pytest.raises(DecisionError) as e:
        decide(_row(amount=_c(None)), "confirm", SCHEMA, {
            "date": CellInput(value="2024-02-31"), "amount": CellInput(value=12.5),
            "type": CellInput(value="gift"), "extra": CellInput(value="x")})
    assert set(e.value.fields) == {"date", "amount", "type", "extra"}


def test_missing_and_bool_rejected():
    with pytest.raises(DecisionError) as e:
        decide(_row(), "confirm", SCHEMA, {"date": CellInput(value="2024-11-12"), "amount": CellInput(value=True)})
    assert set(e.value.fields) == {"amount", "type"}


def test_unclear_row_cannot_confirm():
    with pytest.raises(DecisionError) as e:
        decide(_row(amount=_c(None)), "confirm", SCHEMA)
    assert e.value.fields == ["amount"]
