from ghost_reader.schema import RegisterSchema, dump_schema_yaml, validate_schema_yaml

GOOD = """
name: کھاتہ
columns:
  - {name: تاریخ, type: date}
  - {name: رقم, type: integer_money, default: 100}
  - {name: قسم, type: enum, values: [udhaar, jama]}
language_hints: [urdu, english]
"""


def test_valid_and_round_trip():
    res = validate_schema_yaml(GOOD)
    assert res.errors == [] and res.schema_ is not None
    again = validate_schema_yaml(dump_schema_yaml(res.schema_))
    assert again.errors == [] and again.schema_ == res.schema_
    assert "کھاتہ" in dump_schema_yaml(res.schema_)


def test_all_errors_collected_with_paths():
    bad = """
name: x
columns:
  - {name: c, type: bogus}
  - {name: a, type: integer_money, default: 1.5}
  - {name: a, type: integer_money}
  - {name: b, type: integer_money}
language_hints: [urdu, urdu]
"""
    res = validate_schema_yaml(bad)
    assert res.schema_ is None
    paths = {e.path for e in res.errors}
    assert {"columns.0.type", "columns.1.default", "columns.2.name", "language_hints.1", "total_of"} <= paths
    assert any("'a'" in e.message for e in res.errors if e.path == "columns.1.default")


def test_document_level_errors_are_distinct():
    msgs = {
        validate_schema_yaml("").errors[0].message,
        validate_schema_yaml("a: " + "x" * 102_400).errors[0].message,
        validate_schema_yaml("- 1").errors[0].message,
    }
    assert len(msgs) == 3
    bad = validate_schema_yaml("name: a\ncolumns: [\n")
    assert bad.schema_ is None and bad.errors[0].line is not None


def test_direct_construction_rules():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        RegisterSchema(name="n", columns=[{"name": "a", "type": "text"}, {"name": "a", "type": "text"}])
