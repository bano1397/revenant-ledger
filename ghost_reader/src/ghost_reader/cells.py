"""Normalise one raw reader cell into a consistent Cell."""
from __future__ import annotations

from typing import Any, Protocol

from ghost_reader.dates import parse_date_text
from ghost_reader.models import Cell
from ghost_reader.money import parse_money_text
from ghost_reader.schema import Column, ColumnType, enum_match_key

_CONFIDENCES = ("high", "medium", "low")


class RawCellLike(Protocol):
    """Duck type for a reader cell (task 8.3's RawCell has these fields)."""

    text: str | None
    confidence: Any


def _unclear(raw_text: str | None) -> Cell:
    return Cell(value=None, confidence="low", unclear=True, raw_text=raw_text)


def _match_enum(text: str, column: Column) -> str | None:
    if column.values is not None and text in column.values:
        return text
    return column.enum_lookup().get(enum_match_key(text))


def _parse_value(text: str, column: Column, default_year: int | None) -> str | int | None:
    if column.type is ColumnType.INTEGER_MONEY:
        return parse_money_text(text).paisa
    if column.type is ColumnType.DATE:
        return parse_date_text(text, default_year).iso
    if column.type is ColumnType.ENUM:
        return _match_enum(text, column)
    return text if text.strip() else None


def _clean_confidence(value: Any) -> str:
    if isinstance(value, str) and value in _CONFIDENCES:
        return value
    return "low"


def normalise_cell(raw: RawCellLike | None, column: Column, default_year: int | None = None) -> Cell:
    """Turn a raw reading into a Cell. Never raises; never fills defaults."""
    text = getattr(raw, "text", None) if raw is not None else None
    if not isinstance(text, str):
        return _unclear(None)
    try:
        value = _parse_value(text, column, default_year)
    except Exception:  # noqa: BLE001 - a bad reading must become "unclear", not an error
        value = None
    if value is None:
        return _unclear(text)
    confidence = _clean_confidence(getattr(raw, "confidence", None))
    raw_text = text if column.type is ColumnType.ENUM else None
    return Cell(value=value, confidence=confidence, unclear=False, raw_text=raw_text)  # type: ignore[arg-type]
