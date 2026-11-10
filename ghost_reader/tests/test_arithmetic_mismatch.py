# Feature: ghost-reader, Property 12: Arithmetic mismatch if and only if sum differs from written total
"""**Validates: Requirements 9.1, 9.2, 9.3, 9.4, 9.5, 15.3**"""
from types import SimpleNamespace

from hypothesis import given, settings, strategies as st

from ghost_reader.arithmetic import check_total, compare_totals
from ghost_reader.models import BBox, Cell, ProposedRow
from ghost_reader.schema import Column, ColumnType, RegisterSchema

PAISA = st.integers(min_value=0, max_value=999_999_999_999)
AMOUNTS = st.lists(PAISA, min_size=0, max_size=100)
ANY_TOTAL = st.integers(min_value=-(10**30), max_value=10**30)
# Rupee-sized amounts (multiples of 100 paisa) keep the written text parseable.
RUPEE_AMOUNTS = st.lists(st.integers(min_value=0, max_value=1_000_000).map(lambda r: r * 100), max_size=100)
ODD_AMOUNTS = st.lists(st.integers(min_value=0, max_value=1_000_000), max_size=100)

_SCHEMA = RegisterSchema(
    name="s",
    columns=[Column(name="customer", type=ColumnType.TEXT), Column(name="amount", type=ColumnType.INTEGER_MONEY)],
)


def _rows(amounts: list[int]) -> list[ProposedRow]:
    box = BBox(x_min=0, y_min=0, x_max=1, y_max=1)
    return [
        ProposedRow(
            line_number=i + 1,
            cells={"amount": Cell(value=a, confidence="high", unclear=False)},
            bbox=box,
            status="proposed",
        )
        for i, a in enumerate(amounts)
    ]


def _assert_flag(flag, amounts: list[int], written: int) -> None:
    total = sum(amounts)
    assert flag.mismatch is (total != written)
    assert flag.computed_total_paisa == total
    assert flag.written_total_paisa == written
    assert flag.difference_paisa == written - total
    if total == written:
        assert flag.difference_paisa == 0
    if total > written:
        assert flag.difference_paisa < 0
    for v in (flag.computed_total_paisa, flag.written_total_paisa, flag.difference_paisa, flag.excluded_row_count):
        assert type(v) is int


@settings(max_examples=100)
@given(AMOUNTS, ANY_TOTAL)
def test_compare_totals_any_total(amounts, written):
    _assert_flag(compare_totals(amounts, written), amounts, written)


@settings(max_examples=100)
@given(AMOUNTS, st.sampled_from([-1, 0, 1]))
def test_compare_totals_sum_and_neighbours(amounts, delta):
    written = sum(amounts) + delta
    flag = compare_totals(amounts, written)
    _assert_flag(flag, amounts, written)
    assert flag.mismatch is (delta != 0)


@settings(max_examples=100)
@given(RUPEE_AMOUNTS, st.integers(min_value=-5, max_value=5))
def test_check_total_text_total(amounts, rupee_delta):
    written_paisa = sum(amounts) + rupee_delta * 100
    if written_paisa < 0:
        return
    flag, warnings = check_total(_rows(amounts), _SCHEMA, SimpleNamespace(text=str(written_paisa // 100)))
    assert warnings == [] and flag is not None
    _assert_flag(flag, amounts, written_paisa)
    assert flag.mismatch is (rupee_delta != 0)
    assert flag.excluded_row_count == 0


@settings(max_examples=100)
@given(ODD_AMOUNTS, st.sampled_from([-1, 0, 1]))
def test_check_total_cell_total_off_by_one_paisa(amounts, delta):
    written = sum(amounts) + delta
    if written < 0:
        return
    cell = Cell(value=written, confidence="high", unclear=False)
    flag, warnings = check_total(_rows(amounts), _SCHEMA, cell)
    assert warnings == [] and flag is not None
    _assert_flag(flag, amounts, written)
    assert flag.mismatch is (delta != 0)
