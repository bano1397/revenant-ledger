"""Property tests for month names, year handling and invalid dates."""
import calendar
import re
from datetime import date

from hypothesis import given, strategies as st

from ghost_reader.dates import _MONTH_NAMES, format_iso, parse_date_text

_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$", re.ASCII)
_KNOWN = {n.lower() for names in _MONTH_NAMES.values() for n in names}

# Single-token names only (the table has one entry with an inner space).
_NAME_PAIRS = [
    (num, name)
    for num, names in _MONTH_NAMES.items()
    for name in names
    if " " not in name
]

_years = st.integers(min_value=1000, max_value=9999)
_days = st.integers(min_value=1, max_value=28)


def _recase(name: str, flags: list[bool]) -> str:
    return "".join(
        c.upper() if f else c for c, f in zip(name, flags + [False] * len(name))
    )


@st.composite
def _named(draw: st.DrawFn) -> tuple[int, str]:
    num, name = draw(st.sampled_from(_NAME_PAIRS))
    flags = draw(st.lists(st.booleans(), min_size=len(name), max_size=len(name)))
    return num, _recase(name, flags)


# Feature: ghost-reader, Property 6
# **Validates: Requirements 6.2, 6.3**
@given(_named(), _days, _years, st.booleans())
def test_month_names_map_to_right_month(
    named: tuple[int, str], day: int, year: int, day_first: bool
) -> None:
    month, name = named
    text = f"{day} {name} {year}" if day_first else f"{name} {day} {year}"
    assert parse_date_text(text).iso == format_iso(date(year, month, day))


# Feature: ghost-reader, Property 6
# **Validates: Requirements 6.2, 6.3**
def test_every_month_has_canonical_names_covered() -> None:
    assert {n for n, _ in _NAME_PAIRS} == set(range(1, 13))
    assert parse_date_text("5 نومبر 2024").iso == "2024-11-05"


# Feature: ghost-reader, Property 7
# **Validates: Requirements 6.5, 6.6**
@given(_named(), _days)
def test_no_year_no_default_is_unclear(named: tuple[int, str], day: int) -> None:
    month, name = named
    assert parse_date_text(f"{day} {name}").iso is None
    assert parse_date_text(f"{day}/{month}").iso is None


# Feature: ghost-reader, Property 7
# **Validates: Requirements 6.5, 6.6**
@given(_named(), _days, _years)
def test_default_year_used_when_no_year(
    named: tuple[int, str], day: int, default: int
) -> None:
    month, name = named
    expected = format_iso(date(default, month, day))
    assert parse_date_text(f"{day} {name}", default_year=default).iso == expected
    assert parse_date_text(f"{day}/{month}", default_year=default).iso == expected


# Feature: ghost-reader, Property 7
# **Validates: Requirements 6.5, 6.6**
@given(_named(), _days, _years, _years)
def test_explicit_year_beats_default_year(
    named: tuple[int, str], day: int, year: int, default: int
) -> None:
    month, name = named
    expected = format_iso(date(year, month, day))
    assert parse_date_text(f"{day} {name} {year}", default_year=default).iso == expected
    assert parse_date_text(f"{day}/{month}/{year}", default_year=default).iso == expected


@st.composite
def _invalid_dmy(draw: st.DrawFn) -> tuple[int, int, int]:
    year = draw(_years)
    month = draw(st.sampled_from([2, 4, 6, 9, 11]))  # months shorter than 31 days
    last = calendar.monthrange(year, month)[1]
    day = draw(st.integers(min_value=last + 1, max_value=31))
    return year, month, day


# Feature: ghost-reader, Property 7
# **Validates: Requirements 6.7**
@given(_invalid_dmy())
def test_invalid_calendar_dates_never_adjusted(ymd: tuple[int, int, int]) -> None:
    year, month, day = ymd
    assert parse_date_text(f"{day}/{month}/{year}").iso is None
    assert parse_date_text(f"{year}-{month:02d}-{day:02d}").iso is None
    assert parse_date_text(f"{day}/{month}", default_year=year).iso is None


# Feature: ghost-reader, Property 7
# **Validates: Requirements 6.7**
@given(st.integers(min_value=1001, max_value=9999).filter(lambda y: not calendar.isleap(y)))
def test_feb_29_in_non_leap_year_is_unclear(year: int) -> None:
    assert parse_date_text(f"29/02/{year}").iso is None
    assert parse_date_text(f"29 feb {year}").iso is None


# Feature: ghost-reader, Property 7
# **Validates: Requirements 6.7, 6.11**
@given(_named(), _days, st.integers(min_value=0, max_value=99))
def test_two_digit_years_outside_d_m_yy_are_unclear(
    named: tuple[int, str], day: int, yy: int
) -> None:
    month, name = named
    assert parse_date_text(f"{day} {name} {yy:02d}").iso is None
    assert parse_date_text(f"{day}.{month}.{yy:02d}").iso is None
    assert parse_date_text(f"{day} {month} {yy:02d}").iso is None
    assert parse_date_text(f"{day}/{month}-{yy:02d}").iso is None


# Feature: ghost-reader, Property 7
# **Validates: Requirements 6.11**
@given(_days, st.integers(min_value=1, max_value=12), st.integers(min_value=0, max_value=99),
       st.sampled_from(["/", "-"]), st.booleans(), st.integers(min_value=1000, max_value=9999))
def test_d_m_yy_means_two_thousand_plus_yy(
    day: int, month: int, yy: int, sep: str, padded: bool, default: int
) -> None:
    text = f"{day:02d}{sep}{month:02d}{sep}{yy:02d}" if padded else f"{day}{sep}{month}{sep}{yy:02d}"
    expected = format_iso(date(2000 + yy, month, day))
    assert parse_date_text(text).iso == expected
    assert parse_date_text(text, default_year=default).iso == expected


# Feature: ghost-reader, Property 7
# **Validates: Requirements 6.7, 6.11**
@given(st.integers(min_value=0, max_value=99), st.sampled_from([2, 4, 6, 9, 11]), st.data(),
       st.sampled_from(["/", "-"]))
def test_d_m_yy_invalid_calendar_dates_stay_unclear(
    yy: int, month: int, data: st.DataObject, sep: str
) -> None:
    last = calendar.monthrange(2000 + yy, month)[1]
    day = data.draw(st.integers(min_value=last + 1, max_value=31))
    assert parse_date_text(f"{day}{sep}{month}{sep}{yy:02d}").iso is None


def test_d_m_yy_examples() -> None:
    assert parse_date_text("1/9/26").iso == "2026-09-01"
    assert parse_date_text("۱-۹-۲۶").iso == "2026-09-01"
    assert parse_date_text("31/2/26").iso is None
    assert parse_date_text("29/2/28").iso == "2028-02-29"
    assert parse_date_text("29/2/27").iso is None
    assert parse_date_text("1/9").iso is None  # no year and no page year: still unclear


# Feature: ghost-reader, Property 7
# **Validates: Requirements 6.8**
@given(
    st.text(alphabet=st.characters(categories=("L",)), min_size=1, max_size=12)
    .filter(lambda s: s.lower() not in _KNOWN),
    _days,
    _years,
)
def test_unknown_month_name_is_unclear(name: str, day: int, year: int) -> None:
    assert parse_date_text(f"{day} {name} {year}").iso is None


# Feature: ghost-reader, Property 7
# **Validates: Requirements 6.7, 6.8**
@given(st.text(), st.one_of(st.none(), _years))
def test_arbitrary_text_never_raises_and_iso_is_valid(
    text: str, default: int | None
) -> None:
    iso = parse_date_text(text, default_year=default).iso
    if iso is not None:
        assert _ISO_RE.match(iso)
        y, m, d = (int(p) for p in iso.split("-"))
        date(y, m, d)
