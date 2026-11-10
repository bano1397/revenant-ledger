# Feature: ghost-reader, Property 13: Unclear amounts are excluded and counted, and rows are never changed
"""**Validates: Requirements 9.1, 9.7, 9.10**"""
from types import SimpleNamespace

from hypothesis import given, settings, strategies as st

from ghost_reader.arithmetic import TOTAL_NOT_READ, check_total
from ghost_reader.models import BBox, Cell, ProposedRow
from ghost_reader.schema import Column, ColumnType, RegisterSchema

_BOX = BBox(x_min=0, y_min=0, x_max=1, y_max=1)
ONE_MONEY = RegisterSchema(
    name="one",
    columns=[Column(name="customer", type=ColumnType.TEXT), Column(name="amount", type=ColumnType.INTEGER_MONEY)],
)
TWO_MONEY = RegisterSchema(
    name="two",
    columns=[
        Column(name="given", type=ColumnType.INTEGER_MONEY),
        Column(name="total", type=ColumnType.INTEGER_MONEY),
    ],
    total_of="total",
)
NO_MONEY = RegisterSchema(name="none", columns=[Column(name="customer", type=ColumnType.TEXT)])

# None = unclear cell; "missing" = the column key is absent from the row.
PAISA_OR_UNCLEAR = st.one_of(st.integers(min_value=0, max_value=10**9), st.none(), st.just("missing"))
WRITTEN = st.integers(min_value=0, max_value=10**11)


def _clear(v: int) -> Cell:
    return Cell(value=v, confidence="high", unclear=False)


def _unclear() -> Cell:
    return Cell(value=None, confidence="low", unclear=True)


def _build(values: list, schema: RegisterSchema, other: list[int]) -> list[ProposedRow]:
    column = schema.total_of or "amount"
    rows = []
    for i, v in enumerate(values):
        cells: dict[str, Cell] = {}
        if schema is TWO_MONEY:
            cells["given"] = _clear(other[i % len(other)] if other else 7)
        if v == "missing":
            pass
        else:
            cells[column] = _unclear() if v is None else _clear(v)
        rows.append(ProposedRow(line_number=i + 1, cells=cells, bbox=_BOX, status="proposed"))
    return rows


def _snapshot(rows: list[ProposedRow]):
    return [id(r) for r in rows], [r.model_dump() for r in rows]


def _unchanged(rows, before_ids, before_dump, before_copy):
    assert [id(r) for r in rows] == before_ids
    assert [r.model_dump() for r in rows] == before_dump
    assert rows == before_copy
    assert len(rows) == len(before_ids)  # no extra / balancing rows


@settings(max_examples=100)
@given(
    st.lists(PAISA_OR_UNCLEAR, min_size=0, max_size=40),
    st.lists(st.integers(min_value=0, max_value=10**6), max_size=5),
    st.sampled_from([ONE_MONEY, TWO_MONEY]),
    WRITTEN,
    st.sampled_from([-1, 0, 1]),
    st.booleans(),
)
def test_unclear_excluded_counted_rows_unchanged(values, other, schema, written, delta, as_cell):
    rows = _build(values, schema, other)
    clear = [v for v in values if isinstance(v, int)]
    unclear_count = len(values) - len(clear)
    total = sum(clear)
    written_value = max(0, total + delta) if delta else (total if as_cell else written)
    arg = _clear(written_value) if as_cell else SimpleNamespace(text=str(written_value // 100))
    expected_written = written_value if as_cell else (written_value // 100) * 100

    ids, dump = _snapshot(rows)
    copy = list(rows)
    flag, warnings = check_total(rows, schema, arg)

    assert warnings == [] and flag is not None
    assert flag.excluded_row_count == unclear_count
    assert flag.computed_total_paisa == total
    assert flag.written_total_paisa == expected_written
    assert flag.mismatch is (total != expected_written)
    _unchanged(rows, ids, dump, copy)


@settings(max_examples=100)
@given(
    st.lists(PAISA_OR_UNCLEAR, max_size=40),
    st.sampled_from([ONE_MONEY, TWO_MONEY]),
    st.sampled_from([None, SimpleNamespace(text=None), SimpleNamespace(text="???"), SimpleNamespace(text=""), _unclear()]),
)
def test_missing_total_gives_warning_and_rows_unchanged(values, schema, written):
    rows = _build(values, schema, [])
    ids, dump = _snapshot(rows)
    copy = list(rows)
    assert check_total(rows, schema, written) == (None, [TOTAL_NOT_READ])
    _unchanged(rows, ids, dump, copy)


@settings(max_examples=100)
@given(st.lists(PAISA_OR_UNCLEAR, max_size=40), st.one_of(st.none(), WRITTEN.map(_clear)))
def test_no_money_column_no_flag_no_warning(values, written):
    rows = _build(values, ONE_MONEY, [])
    ids, dump = _snapshot(rows)
    copy = list(rows)
    assert check_total(rows, NO_MONEY, written) == (None, [])
    _unchanged(rows, ids, dump, copy)


def test_two_money_only_total_of_column_is_summed():
    rows = _build([100, None, 250], TWO_MONEY, [9999])
    flag, warnings = check_total(rows, TWO_MONEY, _clear(350))
    assert warnings == [] and flag is not None
    assert (flag.computed_total_paisa, flag.excluded_row_count, flag.mismatch) == (350, 1, False)
