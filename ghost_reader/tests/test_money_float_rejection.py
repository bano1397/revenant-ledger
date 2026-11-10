"""Property 1: Money columns reject every float."""

import json
import math

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from ghost_reader.models import Cell, ReadResult, validate_cell_for_column
from ghost_reader.schema import Column, ColumnType, RegisterSchema, validate_schema_yaml

COLUMN = "رقم"
ANY_FLOAT = st.floats(allow_nan=True, allow_infinity=True) | st.sampled_from(
    [5.0, 1250.0, -0.0, 0.0, math.inf, -math.inf, math.nan]
)
FIELDS = st.sampled_from(["default", "example"])

VALID_YAML = f"""
name: Dukaan
columns:
  - name: {COLUMN}
    type: integer_money
    default: 100
"""


def _yaml_float(x: float) -> str:
    if math.isnan(x):
        return ".nan"
    if math.isinf(x):
        return ".inf" if x > 0 else "-.inf"
    return yaml.safe_dump(x).split("\n")[0]


def _row_dict(value: object) -> dict:
    cell = {"value": value, "confidence": "high", "unclear": False}
    bbox = {"x_min": 0.1, "y_min": 0.1, "x_max": 0.5, "y_max": 0.5}
    return {"schema_name": "s", "rows": [{"line_number": 1, "cells": {COLUMN: cell}, "bbox": bbox}]}


# Feature: ghost-reader, Property 1: Money columns reject every float
# **Validates: Requirements 2.2, 2.3, 15.1**
@settings(max_examples=200, deadline=None)
@given(ANY_FLOAT, FIELDS)
def test_schema_yaml_rejects_float_default_and_example(x: float, field: str) -> None:
    text = f"name: Dukaan\ncolumns:\n  - name: {COLUMN}\n    type: integer_money\n    {field}: {_yaml_float(x)}\n"
    assert isinstance(yaml.safe_load(text)["columns"][0][field], float)
    result = validate_schema_yaml(text)
    assert result.schema_ is None
    assert result.errors
    assert any(e.path.endswith(field) and COLUMN in e.message for e in result.errors)


# Feature: ghost-reader, Property 1: Money columns reject every float
# **Validates: Requirements 2.2, 2.3, 15.1**
@settings(max_examples=200, deadline=None)
@given(ANY_FLOAT, FIELDS)
def test_column_construction_rejects_float(x: float, field: str) -> None:
    with pytest.raises(ValidationError) as info:
        Column(name=COLUMN, type=ColumnType.INTEGER_MONEY, **{field: x})
    assert any(field in e["loc"] for e in info.value.errors())


# Feature: ghost-reader, Property 1: Money columns reject every float
# **Validates: Requirements 2.2, 2.3, 15.1**
@settings(max_examples=200, deadline=None)
@given(ANY_FLOAT)
def test_cell_and_read_result_reject_float_value(x: float) -> None:
    with pytest.raises(ValidationError):
        Cell(value=x, confidence="high", unclear=False)
    with pytest.raises(ValidationError):
        ReadResult.model_validate(_row_dict(x))
    if math.isfinite(x):
        payload = json.dumps(_row_dict(x))
        with pytest.raises(ValidationError):
            ReadResult.model_validate_json(payload)
        with pytest.raises(ValidationError):
            Cell.model_validate_json(json.dumps(_row_dict(x)["rows"][0]["cells"][COLUMN]))


@pytest.mark.parametrize("flag", [True, False])
def test_bool_is_not_a_money_int(flag: bool) -> None:
    with pytest.raises(ValidationError):
        Cell(value=flag, confidence="high", unclear=False)
    with pytest.raises(ValidationError):
        ReadResult.model_validate_json(json.dumps(_row_dict(flag)))
    with pytest.raises(ValidationError):
        Column(name=COLUMN, type=ColumnType.INTEGER_MONEY, default=flag)
    assert validate_schema_yaml(VALID_YAML.replace("100", "true" if flag else "false")).schema_ is None


# Feature: ghost-reader, Property 1: Money columns reject every float
# **Validates: Requirements 2.2, 2.3, 15.1**
@settings(max_examples=200, deadline=None)
@given(ANY_FLOAT)
def test_validate_cell_for_column_rejects_float(x: float) -> None:
    column = Column(name=COLUMN, type=ColumnType.INTEGER_MONEY)
    cell = Cell.model_construct(value=x, confidence="high", unclear=False, raw_text=None)
    with pytest.raises(ValueError, match=COLUMN):
        validate_cell_for_column(cell, column)


# Feature: ghost-reader, Property 1: Money columns reject every float
# **Validates: Requirements 2.2, 2.3, 15.1**
@settings(max_examples=100, deadline=None)
@given(ANY_FLOAT, FIELDS)
def test_rejections_leave_earlier_valid_objects_unchanged(x: float, field: str) -> None:
    good = validate_schema_yaml(VALID_YAML).schema_
    assert isinstance(good, RegisterSchema)
    before = good.model_dump_json()
    result = ReadResult.model_validate(_row_dict(5))
    result_before = result.model_dump_json()

    bad = f"name: Dukaan\ncolumns:\n  - name: {COLUMN}\n    type: integer_money\n    {field}: {_yaml_float(x)}\n"
    assert validate_schema_yaml(bad).schema_ is None
    with pytest.raises(ValidationError):
        ReadResult.model_validate(_row_dict(x))

    assert good.model_dump_json() == before
    assert result.model_dump_json() == result_before
    with pytest.raises(ValidationError):
        result.rows[0].cells[COLUMN].value = x  # type: ignore[misc]
    assert result.model_dump_json() == result_before
