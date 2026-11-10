import pytest

from ghost_reader.money import parse_money_text


@pytest.mark.parametrize(
    "text",
    ["1250/-", "Rs 1250", "rs. 1,250/-", "۱۲۵۰ روپے", "١٢٥٠ روپے", "1,250"],
)
def test_accepts_formats(text):
    assert parse_money_text(text).paisa == 125000


@pytest.mark.parametrize(
    "text", [None, "", "abc", "-5", "12.5", "1 250", "10000000000", "9" * 5000]
)
def test_unclear(text):
    result = parse_money_text(text)
    assert result.paisa is None
    assert result.raw_text == (text or "")


def test_upper_limit():
    assert parse_money_text("9999999999").paisa == 999_999_999_900
