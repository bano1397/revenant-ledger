import yaml
from hypothesis import given
from hypothesis import strategies as st

from ghost_reader.schema import validate_schema_yaml

from strategies import broken_schemas

_yaml_scalars = st.one_of(
    st.none(), st.booleans(), st.integers(), st.floats(allow_nan=True), st.text(max_size=30)
)
_yaml_values = st.recursive(
    _yaml_scalars,
    lambda c: st.one_of(st.lists(c, max_size=4), st.dictionaries(st.text(max_size=10), c, max_size=4)),
    max_leaves=15,
)


# Feature: ghost-reader, Property 15: Invalid schemas are rejected with every error and no object
# **Validates: Requirements 1.5, 1.6, 1.8, 9.9**
@given(broken_schemas())
def test_invalid_schemas_rejected_with_every_error(case):
    text, expected = case
    result = validate_schema_yaml(text)

    assert result.schema_ is None
    assert result.errors
    # All faults are reported at once: at least one error per faulty location.
    assert len(result.errors) >= len(expected)
    for prefix, needles in expected:
        matching = [e for e in result.errors if e.path == prefix or e.path.startswith(prefix + ".")]
        assert matching, f"no error at {prefix!r}; got {[e.path for e in result.errors]}"
        for needle in needles:
            assert any(needle in e.message for e in matching), (
                f"{needle!r} not named in errors at {prefix!r}: {[e.message for e in matching]}"
            )


# Feature: ghost-reader, Property 15: Invalid schemas are rejected with every error and no object
# **Validates: Requirements 1.5, 1.6, 1.8, 9.9**
@given(st.text())
def test_arbitrary_text_never_raises(text):
    result = validate_schema_yaml(text)
    assert (result.schema_ is None) != (not result.errors)


# Feature: ghost-reader, Property 15: Invalid schemas are rejected with every error and no object
# **Validates: Requirements 1.5, 1.6, 1.8, 9.9**
@given(_yaml_values)
def test_arbitrary_yaml_values_never_raise(value):
    text = yaml.safe_dump(value, allow_unicode=True)
    result = validate_schema_yaml(text)
    assert (result.schema_ is None) != (not result.errors)
