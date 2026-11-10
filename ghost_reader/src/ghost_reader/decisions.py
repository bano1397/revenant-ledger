"""Human decision API: turns a proposed row into a confirmed or rejected row.

Pure functions, no I/O. The input row is never mutated.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from ghost_reader.errors import DecisionError
from ghost_reader.models import Cell, ProposedRow, validate_cell_for_column
from ghost_reader.schema import RegisterSchema

Decision = Literal["confirm", "reject"]


class CellInput(BaseModel):
    """A human-supplied cell value. ``value`` is str, int paisa, or None (unclear).

    Typed as Any so that bad types (float, bool) are reported by field in
    ``DecisionError`` instead of failing at construction.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    value: Any = None
    unclear: bool = False


def _to_input(item: Any) -> CellInput:
    if isinstance(item, CellInput):
        return item
    if isinstance(item, Cell):
        return CellInput(value=item.value, unclear=item.unclear)
    return CellInput(value=item)


def _human_cell(item: CellInput, column: Any) -> Cell:
    """Build a high-confidence cell or raise ValueError/ValidationError."""
    value = item.value
    if item.unclear or value is None:
        raise ValueError("value is unclear")
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError(f"unsupported value type {type(value).__name__}")
    if isinstance(value, str) and not value.strip():
        raise ValueError("value is blank")
    cell = Cell(value=value, confidence="high", unclear=False, raw_text=None)
    validate_cell_for_column(cell, column)
    return cell


def decide(
    row: ProposedRow,
    decision: Decision,
    schema: RegisterSchema,
    cells: dict[str, CellInput] | None = None,
) -> ProposedRow:
    """Return a new row with the human decision applied."""
    if row.status != "proposed":
        raise DecisionError("row has already been decided")
    if decision not in ("confirm", "reject"):
        raise DecisionError(f"invalid decision {decision!r}; expected 'confirm' or 'reject'")
    if decision == "reject":
        return row.model_copy(update={"status": "rejected"})

    supplied: dict[str, Any] = dict(row.cells) if cells is None else dict(cells)
    column_names = {c.name for c in schema.columns}
    bad: list[str] = [name for name in supplied if name not in column_names]
    reasons: dict[str, str] = {name: "unknown column" for name in bad}
    confirmed: dict[str, Cell] = {}
    for column in schema.columns:
        if column.name not in supplied:
            bad.append(column.name)
            reasons[column.name] = "missing"
            continue
        try:
            confirmed[column.name] = _human_cell(_to_input(supplied[column.name]), column)
        except (ValueError, ValidationError) as exc:
            bad.append(column.name)
            reasons[column.name] = str(exc).splitlines()[0]
    if bad:
        detail = "; ".join(f"{name}: {reasons[name]}" for name in bad)
        raise DecisionError(f"cannot confirm row, fix these fields: {detail}", fields=bad)
    return row.model_copy(update={"status": "confirmed", "cells": confirmed})
