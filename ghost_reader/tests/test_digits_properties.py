"""Property tests for the Digit_Normaliser."""

from hypothesis import given, strategies as st

from ghost_reader.digits import normalise_digits
from strategies import digit_mixed

_ARABIC_INDIC = {chr(0x0660 + i): str(i) for i in range(10)}
_PERSIAN_URDU = {chr(0x06F0 + i): str(i) for i in range(10)}
_EXPECTED = {**_ARABIC_INDIC, **_PERSIAN_URDU}

# Text rich in digits of all three sets, letters, Urdu script and punctuation.
_text = st.text(
    alphabet=st.one_of(
        st.sampled_from(list("0123456789") + list(_EXPECTED) + list("abcXYZ Rs.,/-")),
        st.characters(),
    ),
    max_size=60,
)


# Feature: ghost-reader, Property 4
# **Validates: Requirements 2.4, 6.1**
@given(_text)
def test_digit_wise_mapping_leaves_others_alone(text: str) -> None:
    out = normalise_digits(text)
    assert len(out) == len(text)
    for src, dst in zip(text, out):
        assert dst == _EXPECTED.get(src, src)
    assert normalise_digits(out) == out


# Feature: ghost-reader, Property 4
# **Validates: Requirements 2.4, 6.1**
@given(st.text(alphabet="0123456789", max_size=30).flatmap(lambda s: st.tuples(st.just(s), digit_mixed(s))))
def test_mixed_digit_sets_normalise_to_original(pair: tuple[str, str]) -> None:
    original, mixed = pair
    assert normalise_digits(mixed) == original


# Feature: ghost-reader, Property 4
# **Validates: Requirements 2.4, 6.1**
@given(st.text(max_size=40).flatmap(lambda s: st.tuples(st.just(s), digit_mixed(s))))
def test_mixed_text_with_other_characters(pair: tuple[str, str]) -> None:
    original, mixed = pair
    # Original may itself contain non-ASCII digits; those normalise too.
    assert normalise_digits(mixed) == normalise_digits(original)
