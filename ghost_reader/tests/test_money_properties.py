"""Property and unit tests for the Money_Text_Parser."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ghost_reader.money import parse_money_text
from tests.strategies import digit_mixed

_MARKERS = ["Rs", "rs.", "RS", "روپے", "/-"]
_WS = st.sampled_from(["", " ", "  ", "\t"])


@st.composite
def money_texts(draw: st.DrawFn) -> tuple[int, str]:
    n = draw(st.integers(min_value=0, max_value=9_999_999_999))
    if draw(st.booleans()):
        sep = draw(st.sampled_from([",", "،"]))
        body = f"{n:,}".replace(",", sep)
    else:
        body = str(n)
    body = draw(digit_mixed(body))
    prefix = draw(st.one_of(st.just(""), st.sampled_from(_MARKERS)))
    suffix = draw(st.one_of(st.just(""), st.sampled_from(_MARKERS)))
    text = draw(_WS) + prefix + draw(_WS) + body + draw(_WS) + suffix + draw(_WS)
    return n, text


# Feature: ghost-reader, Property 2: Money text converts to exact integer paisa
# **Validates: Requirements 2.1, 2.4, 2.5, 2.6, 15.10**
@given(money_texts())
def test_money_text_converts_to_exact_paisa(case: tuple[int, str]) -> None:
    n, text = case
    result = parse_money_text(text)
    assert result.paisa == n * 100
    assert type(result.paisa) is int


@pytest.mark.parametrize(
    "text",
    ["1250/-", "Rs 1250", "rs. 1,250/-", "۱۲۵۰ روپے", "١٢٥٠ روپے", "1,250"],
)
def test_requirement_2_6_samples(text: str) -> None:
    assert parse_money_text(text).paisa == 125000


def test_upper_boundary_accepted() -> None:
    assert parse_money_text("9,999,999,999").paisa == 999_999_999_900


def test_over_boundary_is_unclear() -> None:
    result = parse_money_text("10,000,000,000")
    assert result.paisa is None
    assert result.raw_text == "10,000,000,000"
