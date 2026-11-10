"""Frozen Pydantic data models for Ghost Reader results."""
from __future__ import annotations

import datetime
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from ghost_reader.schema import Column, ColumnType

Confidence = Literal["high", "medium", "low"]
RowStatus = Literal["proposed", "confirmed", "rejected"]
PaisaInt = Annotated[StrictInt, Field(ge=0, le=999_999_999_999)]
Warning300 = Annotated[str, Field(min_length=1, max_length=300)]
Coord = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

_FROZEN = ConfigDict(frozen=True, extra="forbid")


class BBox(BaseModel):
    model_config = _FROZEN

    x_min: Coord
    y_min: Coord
    x_max: Coord
    y_max: Coord

    @model_validator(mode="after")
    def _check_order(self) -> BBox:
        if self.x_min > self.x_max:
            raise ValueError("x_min must be <= x_max")
        if self.y_min > self.y_max:
            raise ValueError("y_min must be <= y_max")
        return self


class Cell(BaseModel):
    model_config = _FROZEN

    # left_to_right: str is tried first, then strict int. A float such as
    # 1250.0 matches neither, so it is rejected instead of coerced.
    value: Annotated[str | PaisaInt | None, Field(union_mode="left_to_right")]
    confidence: Confidence
    unclear: bool
    raw_text: str | None = None

    @model_validator(mode="after")
    def _check_invariants(self) -> Cell:
        if self.unclear != (self.value is None):
            raise ValueError("unclear must be true exactly when value is None")
        if self.unclear and self.confidence != "low":
            raise ValueError("an unclear cell must have confidence 'low'")
        return self


class ProposedRow(BaseModel):
    model_config = _FROZEN

    line_number: int = Field(ge=1)
    cells: dict[str, Cell]
    bbox: BBox
    status: RowStatus = "proposed"
    warnings: list[Warning300] = []


class ArithmeticFlag(BaseModel):
    model_config = _FROZEN

    mismatch: bool
    computed_total_paisa: StrictInt
    written_total_paisa: StrictInt
    difference_paisa: StrictInt
    excluded_row_count: int = Field(ge=0)

    @model_validator(mode="after")
    def _check_totals(self) -> ArithmeticFlag:
        if self.difference_paisa != self.written_total_paisa - self.computed_total_paisa:
            raise ValueError("difference_paisa must equal written - computed")
        if self.mismatch != (self.difference_paisa != 0):
            raise ValueError("mismatch must be true exactly when difference_paisa != 0")
        return self


class ReadResult(BaseModel):
    model_config = _FROZEN

    schema_name: str = Field(min_length=1, max_length=100)
    rows: list[ProposedRow] = Field(max_length=200)
    arithmetic: ArithmeticFlag | None = None
    model: str | None = Field(default=None, min_length=1, max_length=100)
    warnings: list[Warning300] = Field(default=[], max_length=50)

    @model_validator(mode="after")
    def _check_line_numbers(self) -> ReadResult:
        for index, row in enumerate(self.rows, start=1):
            if row.line_number != index:
                raise ValueError(f"line numbers must be 1..n in order; row {index} has {row.line_number}")
        return self


def validate_cell_for_column(cell: Cell, column: Column) -> None:
    """Check a cell's value against its column type; raise ValueError naming the column.

    An unclear cell (value None) is accepted here: it is a legitimate pipeline
    output, and the human decision API rejects it separately.
    """
    value = cell.value
    if value is None:
        return
    name = column.name
    if column.type is ColumnType.INTEGER_MONEY:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"column '{name}': money value must be an integer paisa, got {type(value).__name__}")
    elif isinstance(value, bool) or not isinstance(value, str):
        raise ValueError(f"column '{name}': value must be a string, got {type(value).__name__}")
    elif column.type is ColumnType.DATE:
        if not _ISO_DATE.fullmatch(value):
            raise ValueError(f"column '{name}': date must be ISO YYYY-MM-DD, got {value!r}")
        try:
            datetime.date.fromisoformat(value)
        except ValueError:
            raise ValueError(f"column '{name}': not a real calendar date: {value!r}") from None
    elif column.type is ColumnType.ENUM:
        if column.values is None or value not in column.values:
            raise ValueError(f"column '{name}': {value!r} is not one of the allowed values")
