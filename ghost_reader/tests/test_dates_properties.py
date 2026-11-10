"""Property tests for the Date_Parser."""
import re
from datetime import date

from hypothesis import given, strategies as st

from ghost_reader.dates import format_iso, parse_date_text
from strategies import digit_mixed, valid_dates

_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$", re.ASCII)


def _dmy(d: date) -> str:
    return f"{d.day:02d}/{d.month:02d}/{d.year:04d}"


@st.composite
def _iso_and_variant(draw: st.DrawFn, render) -> tuple[date, str]:
    d = draw(valid_dates())
    return d, draw(digit_mixed(render(d)))


# Feature: ghost-reader, Property 5
# **Validates: Requirements 6.1, 6.4, 6.9, 6.10, 15.6**
@given(valid_dates())
def test_format_iso_shape_and_round_trip(d: date) -> None:
    text = format_iso(d)
    assert _ISO_RE.match(text)
    assert parse_date_text(text).iso == text


# Feature: ghost-reader, Property 5
# **Validates: Requirements 6.1, 6.4, 6.9, 6.10, 15.6**
@given(_iso_and_variant(format_iso))
def test_iso_text_digit_set_independent(pair: tuple[date, str]) -> None:
    d, mixed = pair
    assert parse_date_text(mixed).iso == format_iso(d)


# Feature: ghost-reader, Property 5
# **Validates: Requirements 6.1, 6.4, 6.9, 6.10, 15.6**
@given(_iso_and_variant(_dmy))
def test_dmy_text_digit_set_independent(pair: tuple[date, str]) -> None:
    d, mixed = pair
    assert parse_date_text(mixed).iso == format_iso(d)
