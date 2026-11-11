"""Shared live check for generated reader regressions (needs GEMINI_API_KEY)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent

# Correction field name -> khata schema column name.
FIELD_TO_COLUMN = {
    "date": "date",
    "customer": "customer",
    "item": "item",
    "amount_paisa": "amount",
    "type": "type",
}


def _same(actual: Any, expected: Any) -> bool:
    if isinstance(expected, str) and isinstance(actual, str):
        return actual.strip() == expected.strip()
    return actual == expected


def assert_reader_gets_corrected_value(case: dict[str, Any]) -> None:
    """Read the saved crop; some row must hold the corrected value in the field."""
    from ghost_reader import GeminiReader, load_bundled_schema, read_page

    image = (HERE / case["crop"]).read_bytes()
    result = read_page(image, load_bundled_schema("khata"), GeminiReader())
    column = FIELD_TO_COLUMN[case["field"]]
    values = [row.cells[column].value for row in result.rows if column in row.cells]
    assert any(_same(v, case["corrected_value"]) for v in values), (
        f"reader did not return the corrected {case['field']} "
        f"for correction {case['correction_id']}"
    )
