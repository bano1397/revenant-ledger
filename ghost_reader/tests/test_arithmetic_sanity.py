from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from ghost_reader.arithmetic import check_total, compare_totals
from ghost_reader.models import BBox, Cell, ProposedRow
from ghost_reader.schema import Column, ColumnType, RegisterSchema


def _schema() -> RegisterSchema:
    return RegisterSchema(
        name="s",
        columns=[Column(name="customer", type=ColumnType.TEXT), Column(name="amount", type=ColumnType.INTEGER_MONEY)],
    )


def _row(n: int, cell: Cell) -> ProposedRow:
    return ProposedRow(line_number=n, cells={"amount": cell}, bbox=BBox(x_min=0, y_min=0, x_max=1, y_max=1))


def test_compare_totals_large_and_negative():
    big = [999_999_999_999] * 200
    flag = compare_totals(big, 5)
    assert flag.computed_total_paisa == 200 * 999_999_999_999
    assert flag.difference_paisa < 0 and flag.mismatch
    assert not compare_totals([100, 200], 300).mismatch
    with pytest.raises(ValidationError):
        compare_totals([1], 5.0)  # type: ignore[arg-type]


def test_check_total_paths():
    ok = Cell(value=100, confidence="high", unclear=False)
    bad = Cell(value=None, confidence="low", unclear=True)
    rows = [_row(1, ok), _row(2, bad)]
    flag, warns = check_total(rows, _schema(), SimpleNamespace(text="150"))
    assert warns == [] and flag is not None
    assert (flag.computed_total_paisa, flag.excluded_row_count, flag.mismatch) == (100, 1, True)
    assert check_total(rows, _schema(), None) == (None, ["page total was not read"])
    assert check_total(rows, _schema(), SimpleNamespace(text="???"))[1] == ["page total was not read"]
    f2, _ = check_total(rows, _schema(), Cell(value=100, confidence="high", unclear=False))
    assert f2 is not None and not f2.mismatch
    no_money = RegisterSchema(name="s", columns=[Column(name="c", type=ColumnType.TEXT)])
    assert check_total(rows, no_money, None) == (None, [])
