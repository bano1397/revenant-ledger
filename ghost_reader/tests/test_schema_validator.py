"""Example-based unit tests for the Schema_Validator (Requirement 1: 1.2, 1.3, 1.4, 1.7, 1.11)."""

from __future__ import annotations

import yaml

from ghost_reader.schema import MAX_SCHEMA_BYTES, SchemaValidation, validate_schema_yaml


def _doc(columns: list[dict], **top) -> str:
    data = {"name": "reg", "columns": columns, **top}
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)


def _text_cols(n: int) -> list[dict]:
    return [{"name": f"c{i}", "type": "text"} for i in range(n)]


def _enum(values: list[str]) -> str:
    return _doc([{"name": "e", "type": "enum", "values": values}])


def _ok(res: SchemaValidation) -> None:
    assert res.errors == [], res.errors
    assert res.schema_ is not None


def _rejected(res: SchemaValidation, path: str | None = None) -> None:
    assert res.schema_ is None
    assert res.errors
    if path is not None:
        assert path in {e.path for e in res.errors}, res.errors


# --- 1.7 malformed YAML ---------------------------------------------------


def test_malformed_yaml_reports_known_line_number():
    # Line 3 opens a flow mapping that is never closed.
    text = "name: reg\ncolumns:\n  - {name: a, type: text\nlanguage_hints: [urdu]\n"
    res = validate_schema_yaml(text)
    _rejected(res)
    assert len(res.errors) == 1
    err = res.errors[0]
    assert "malformed YAML" in err.message
    assert err.line == 4  # the flow mapping opened on line 3 is first found broken at line 4


def test_malformed_yaml_unclosed_quote_line_number():
    text = 'name: reg\nother: ok\nbad: "unterminated\n'
    res = validate_schema_yaml(text)
    _rejected(res)
    # The quote opens on line 3; PyYAML detects it at end of stream, reported as line 4.
    assert res.errors[0].line == 4


def test_malformed_yaml_bad_indent_first_line_is_one_based():
    res = validate_schema_yaml("a: b: c\n")
    _rejected(res)
    assert res.errors[0].line == 1


# --- 1.11 document-level rejections ----------------------------------------


def test_document_level_rejections_have_distinct_messages_and_no_schema():
    empty = validate_schema_yaml("")
    blank = validate_schema_yaml("   \n\t \n")
    big = validate_schema_yaml("a: " + "x" * MAX_SCHEMA_BYTES)
    non_map = validate_schema_yaml("- 1\n- 2\n")
    scalar = validate_schema_yaml("just text")
    for r in (empty, blank, big, non_map, scalar):
        _rejected(r)
        assert len(r.errors) == 1
    assert "empty" in empty.errors[0].message
    assert blank.errors[0].message == empty.errors[0].message
    assert "100 KB" in big.errors[0].message
    assert "mapping" in non_map.errors[0].message
    assert scalar.errors[0].message == non_map.errors[0].message
    assert len({empty.errors[0].message, big.errors[0].message, non_map.errors[0].message}) == 3


def test_comment_only_document_is_empty():
    res = validate_schema_yaml("# nothing here\n")
    _rejected(res)
    assert "empty" in res.errors[0].message


def _padded(total_bytes: int) -> str:
    base = _doc(_text_cols(1))
    pad = total_bytes - len(base.encode("utf-8"))
    assert pad >= 2
    return base + "#" + "x" * (pad - 2) + "\n"


def test_size_boundary_exactly_102400_bytes_is_allowed():
    text = _padded(MAX_SCHEMA_BYTES)
    assert len(text.encode("utf-8")) == 102_400
    _ok(validate_schema_yaml(text))


def test_size_boundary_102401_bytes_is_rejected():
    text = _padded(MAX_SCHEMA_BYTES + 1)
    assert len(text.encode("utf-8")) == 102_401
    res = validate_schema_yaml(text)
    _rejected(res)
    assert "100 KB" in res.errors[0].message


def test_size_is_measured_in_bytes_not_characters():
    # Urdu letters are 2 bytes each in UTF-8: 51,201 chars = 102,402 bytes.
    text = "#" + "ا" * 51_200 + "\n" + _doc(_text_cols(1))
    assert len(text) < MAX_SCHEMA_BYTES
    res = validate_schema_yaml(text)
    _rejected(res)
    assert "100 KB" in res.errors[0].message


# --- 1.2 columns -----------------------------------------------------------


def test_column_count_boundaries():
    _ok(validate_schema_yaml(_doc(_text_cols(1))))
    _ok(validate_schema_yaml(_doc(_text_cols(50))))
    _rejected(validate_schema_yaml(_doc([])), "columns")
    _rejected(validate_schema_yaml(_doc(_text_cols(51))), "columns")


def test_missing_columns_key_rejected():
    _rejected(validate_schema_yaml("name: reg\n"), "columns")


def test_column_name_length_boundaries():
    _ok(validate_schema_yaml(_doc([{"name": "a" * 64, "type": "text"}])))
    _rejected(validate_schema_yaml(_doc([{"name": "a" * 65, "type": "text"}])), "columns.0.name")
    _rejected(validate_schema_yaml(_doc([{"name": "", "type": "text"}])), "columns.0.name")


def test_urdu_script_names_and_values_accepted():
    res = validate_schema_yaml(
        _doc(
            [
                {"name": "گاہک", "type": "text"},
                {"name": "رقم", "type": "integer_money", "default": 500},
                {"name": "قسم", "type": "enum", "values": ["ادھار", "جمع"]},
            ],
            language_hints=["urdu"],
        )
    )
    _ok(res)
    assert [c.name for c in res.schema_.columns] == ["گاہک", "رقم", "قسم"]
    assert res.schema_.columns[2].values == ["ادھار", "جمع"]


def test_urdu_column_name_length_counts_characters():
    _ok(validate_schema_yaml(_doc([{"name": "ک" * 64, "type": "text"}])))
    _rejected(validate_schema_yaml(_doc([{"name": "ک" * 65, "type": "text"}])), "columns.0.name")


# --- 1.3 enums ------------------------------------------------------------


def test_enum_value_count_boundaries():
    _ok(validate_schema_yaml(_enum(["v0"])))
    _ok(validate_schema_yaml(_enum([f"v{i}" for i in range(100)])))
    res = validate_schema_yaml(_enum([f"v{i}" for i in range(101)]))
    _rejected(res, "columns.0.values")
    assert "1 to 100" in res.errors[0].message


def test_enum_without_or_with_empty_values_rejected():
    _rejected(validate_schema_yaml(_doc([{"name": "e", "type": "enum"}])), "columns.0.values")
    _rejected(validate_schema_yaml(_enum([])), "columns.0.values")


def test_enum_value_length_boundaries():
    _ok(validate_schema_yaml(_enum(["a" * 64])))
    _rejected(validate_schema_yaml(_enum(["a" * 65])), "columns.0.values.0")
    _rejected(validate_schema_yaml(_enum(["ok", ""])), "columns.0.values.1")


def test_duplicate_enum_value_rejected():
    res = validate_schema_yaml(_enum(["udhaar", "jama", "udhaar"]))
    _rejected(res, "columns.0.values.2")
    assert any("duplicate enum value 'udhaar'" in e.message for e in res.errors)


def test_values_on_non_enum_column_rejected():
    _rejected(
        validate_schema_yaml(_doc([{"name": "t", "type": "text", "values": ["a"]}])), "columns.0.values"
    )


# --- 1.4 language hints ----------------------------------------------------


def test_language_hint_counts():
    all_hints = ["urdu", "roman_urdu", "english"]
    for n in range(4):
        _ok(validate_schema_yaml(_doc(_text_cols(1), language_hints=all_hints[:n])))
    _ok(validate_schema_yaml(_doc(_text_cols(1))))  # omitted entirely


def test_four_language_hints_rejected():
    res = validate_schema_yaml(
        _doc(_text_cols(1), language_hints=["urdu", "roman_urdu", "english", "urdu"])
    )
    _rejected(res, "language_hints")


def test_repeated_language_hint_rejected():
    res = validate_schema_yaml(_doc(_text_cols(1), language_hints=["urdu", "urdu"]))
    _rejected(res, "language_hints.1")
    assert any("repeated" in e.message for e in res.errors)


def test_unknown_language_hint_rejected():
    _rejected(validate_schema_yaml(_doc(_text_cols(1), language_hints=["klingon"])), "language_hints.0")


# --- total_of rules ----------------------------------------------------------


def _money(name: str) -> dict:
    return {"name": name, "type": "integer_money"}


def test_two_money_columns_without_total_of_rejected():
    res = validate_schema_yaml(_doc([_money("a"), _money("b")]))
    _rejected(res, "total_of")
    assert "a, b" in res.errors[0].message


def test_total_of_unknown_column_rejected():
    _rejected(validate_schema_yaml(_doc([_money("a"), _money("b")], total_of="zzz")), "total_of")


def test_total_of_non_money_column_rejected():
    cols = [_money("a"), {"name": "t", "type": "text"}]
    res = validate_schema_yaml(_doc(cols, total_of="t"))
    _rejected(res, "total_of")
    assert "integer_money" in res.errors[0].message


def test_total_of_with_no_money_column_rejected():
    _rejected(validate_schema_yaml(_doc(_text_cols(1), total_of="c0")), "total_of")


def test_valid_total_of_accepted():
    res = validate_schema_yaml(_doc([_money("a"), _money("b")], total_of="b"))
    _ok(res)
    assert res.schema_.total_of == "b"


def test_single_money_column_without_total_of_accepted():
    res = validate_schema_yaml(_doc([_money("a"), {"name": "t", "type": "text"}]))
    _ok(res)
    assert res.schema_.total_of is None


# --- Req 2.2 / 2.3 money defaults ---------------------------------------------


def test_float_default_on_money_rejected_naming_column():
    res = validate_schema_yaml(_doc([{"name": "amount", "type": "integer_money", "default": 1250.0}]))
    _rejected(res, "columns.0.default")
    err = next(e for e in res.errors if e.path == "columns.0.default")
    assert "'amount'" in err.message


def test_float_example_on_money_rejected_naming_column():
    res = validate_schema_yaml(_doc([{"name": "amount", "type": "integer_money", "example": 12.5}]))
    _rejected(res, "columns.0.example")
    err = next(e for e in res.errors if e.path == "columns.0.example")
    assert "'amount'" in err.message


def test_integer_default_and_example_on_money_accepted():
    res = validate_schema_yaml(
        _doc([{"name": "amount", "type": "integer_money", "default": 125000, "example": 0}])
    )
    _ok(res)
    assert res.schema_.columns[0].default == 125000


def test_default_on_non_money_column_rejected():
    for col_type in ("text", "date"):
        res = validate_schema_yaml(_doc([{"name": "x", "type": col_type, "default": 5}]))
        _rejected(res, "columns.0.default")
        assert any("integer_money" in e.message and "'x'" in e.message for e in res.errors)
    res = validate_schema_yaml(
        _doc([{"name": "x", "type": "enum", "values": ["a"], "default": 5}])
    )
    _rejected(res, "columns.0.default")
