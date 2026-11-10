"""Schema serialise/parse round-trip tests."""

from hypothesis import given

from ghost_reader.schema import dump_schema_yaml, validate_schema_yaml
from tests.strategies import register_schemas


# Feature: ghost-reader, Property 16: Register_Schema serialise and parse round-trip
# **Validates: Requirements 1.1, 1.9, 1.10, 15.5**
@given(register_schemas())
def test_schema_roundtrip(schema):
    text = dump_schema_yaml(schema)
    first = validate_schema_yaml(text)
    assert first.errors == []
    assert first.schema_ == schema

    text2 = dump_schema_yaml(first.schema_)
    second = validate_schema_yaml(text2)
    assert second.errors == []
    assert second.schema_ == schema
    assert text2 == text
    assert dump_schema_yaml(second.schema_) == text2
