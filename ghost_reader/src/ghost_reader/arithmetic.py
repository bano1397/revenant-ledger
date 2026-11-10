"""Arithmetic_Checker: compare the sum of a money column with the written page total.

Integer paisa only. Rows are never modified; the result is a flag plus warnings.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from ghost_reader.models import ArithmeticFlag, Cell, ProposedRow
from ghost_reader.money import parse_money_text
from ghost_reader.schema import ColumnType, RegisterSchema

TOTAL_NOT_READ = "page total was not read"


class RawCellLike(Protocol):
    """Anything with a `text` attribute (e.g. RawCell from the reader)."""

    text: str | None


def compare_totals(amounts: Sequence[int], written_total: int, excluded: int = 0) -> ArithmeticFlag:
    computed = sum(amounts)
    return ArithmeticFlag(
        mismatch=computed != written_total,
        computed_total_paisa=computed,
        written_total_paisa=written_total,
        difference_paisa=written_total - computed,
        excluded_row_count=excluded,
    )


def _total_column(schema: RegisterSchema) -> str | None:
    if schema.total_of is not None:
        return schema.total_of
    money = [c.name for c in schema.columns if c.type is ColumnType.INTEGER_MONEY]
    return money[0] if len(money) == 1 else None


def _written_paisa(written_total: RawCellLike | Cell | None) -> int | None:
    if written_total is None:
        return None
    if isinstance(written_total, Cell):
        value = written_total.value
        if written_total.unclear or isinstance(value, bool) or not isinstance(value, int):
            return None
        return value
    text = getattr(written_total, "text", None)
    return parse_money_text(text).paisa


def check_total(
    rows: list[ProposedRow],
    schema: RegisterSchema,
    written_total: RawCellLike | Cell | None,
) -> tuple[ArithmeticFlag | None, list[str]]:
    column = _total_column(schema)
    if column is None:
        return None, []
    written = _written_paisa(written_total)
    if written is None:
        return None, [TOTAL_NOT_READ]
    amounts: list[int] = []
    excluded = 0
    for row in rows:
        cell = row.cells.get(column)
        value = None if cell is None or cell.unclear else cell.value
        if isinstance(value, int) and not isinstance(value, bool):
            amounts.append(value)
        else:
            excluded += 1
    return compare_totals(amounts, written, excluded), []
