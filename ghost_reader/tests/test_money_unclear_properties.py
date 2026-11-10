"""Property tests: unparseable or out-of-range money is unclear, never guessed."""

from hypothesis import given
from hypothesis import strategies as st

from ghost_reader.money import MAX_PAISA, parse_money_text

_MARKERS = ["Rs", "rs.", "RS", "روپے", "/-"]
_WS = st.sampled_from(["", " ", "  ", "\t"])
_SEPS = st.sampled_from([",", "،"])
# Characters that are never valid inside a rupee amount.
_BAD_CHARS = st.sampled_from(["-", ".", "x", "a", "Z", " ", "+", "٫", "e"])
_DIGITS = st.text(alphabet="0123456789", min_size=2, max_size=12)


def _assert_unclear(text: str) -> None:
    result = parse_money_text(text)
    assert result.paisa is None
    assert result.raw_text == text


# Texts that are empty after marker stripping (only markers, whitespace, separators).
_empty_texts = st.lists(
    st.one_of(st.sampled_from(_MARKERS), st.sampled_from([" ", "\t", ",", "،"])),
    max_size=6,
).map("".join)

# Texts with no digit at all (letters, punctuation, markers), excluding digit-like chars.
_no_digit_texts = st.lists(
    st.sampled_from(list("abcdefgxyzABCXYZ.-+ ,،/!?") + ["روپے", "Rs", "ہے"]),
    min_size=1,
    max_size=12,
).map("".join)


@st.composite
def _bad_char_texts(draw: st.DrawFn) -> str:
    digits = draw(_DIGITS)
    pos = draw(st.integers(min_value=1, max_value=len(digits) - 1))
    bad = draw(_BAD_CHARS)
    body = digits[:pos] + bad + digits[pos:]
    if draw(st.booleans()):  # also try the bad char at the front
        body = draw(st.sampled_from(["-", "+", "x"])) + digits
    prefix = draw(st.one_of(st.just(""), st.sampled_from(_MARKERS)))
    return draw(_WS) + prefix + draw(_WS) + body + draw(_WS)


@st.composite
def _too_large_texts(draw: st.DrawFn) -> str:
    n = draw(
        st.one_of(
            st.integers(min_value=10_000_000_000, max_value=10**30),
            st.integers(min_value=10**30, max_value=10**120),
        )
    )
    body = str(n)
    if draw(st.booleans()):
        body = f"{n:,}".replace(",", draw(_SEPS))
    if draw(st.booleans()):
        body = "0" * draw(st.integers(min_value=1, max_value=30)) + body
    prefix = draw(st.one_of(st.just(""), st.sampled_from(_MARKERS)))
    suffix = draw(st.one_of(st.just(""), st.sampled_from(_MARKERS)))
    return draw(_WS) + prefix + draw(_WS) + body + draw(_WS) + suffix


# Feature: ghost-reader, Property 3: Unparseable or out-of-range money is unclear and never guessed
# **Validates: Requirements 2.7, 2.8, 2.9**
@given(_empty_texts)
def test_empty_after_stripping_is_unclear(text: str) -> None:
    _assert_unclear(text)


# Feature: ghost-reader, Property 3
# **Validates: Requirements 2.7**
@given(_no_digit_texts)
def test_no_digit_is_unclear(text: str) -> None:
    _assert_unclear(text)


# Feature: ghost-reader, Property 3
# **Validates: Requirements 2.7, 2.9**
@given(_bad_char_texts())
def test_invalid_character_is_unclear(text: str) -> None:
    _assert_unclear(text)


# Feature: ghost-reader, Property 3
# **Validates: Requirements 2.8**
@given(_too_large_texts())
def test_over_range_is_unclear(text: str) -> None:
    _assert_unclear(text)


# Feature: ghost-reader, Property 3
# **Validates: Requirements 2.7**
def test_none_is_unclear() -> None:
    assert parse_money_text(None).paisa is None


# Feature: ghost-reader, Property 3
# **Validates: Requirements 2.7, 2.8, 2.9**
@given(st.text())
def test_never_raises_and_never_guesses(text: str) -> None:
    result = parse_money_text(text)
    assert result.raw_text == text or result.paisa is not None
    if result.paisa is None:
        assert result.raw_text == text
    else:
        assert type(result.paisa) is int
        assert 0 <= result.paisa <= MAX_PAISA
        assert result.paisa % 100 == 0
