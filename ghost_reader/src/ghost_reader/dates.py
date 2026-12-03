"""Date_Parser: turn handwritten date text into ISO dates, never guessing."""
from __future__ import annotations

import datetime
import re

from pydantic import BaseModel, ConfigDict

from ghost_reader.digits import normalise_digits

_SEPARATORS = re.compile(r"[\s/\-.،,]+")
_NUMBER = re.compile(r"[0-9]+")
# D/M/YY or D-M-YY (same separator twice): the two-digit year means 2000 + YY.
_SHORT_YEAR = re.compile(r"([0-9]{1,2})([/-])([0-9]{1,2})\2([0-9]{2})")
SHORT_YEAR_CENTURY = 2000
# Arabic letter forms that look the same as the Urdu ones; fold them together.
_LETTER_FOLD = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ە": "ہ", "ۃ": "ہ"})

_MONTH_NAMES: dict[int, tuple[str, ...]] = {
    1: ("جنوری", "جنورى", "janwari", "janvari", "january", "jan"),
    2: ("فروری", "فرورى", "farwari", "farvari", "faravari", "february", "feb"),
    3: ("مارچ", "march", "mar", "mart"),
    4: ("اپریل", "اپرىل", "april", "apr", "aprail"),
    5: ("مئی", "مئ", "مے", "می", "mai", "mei", "may"),
    6: ("جون", "jun", "june"),
    7: ("جولائی", "جولائ", "جولای", "julai", "july", "jul"),
    8: ("اگست", "agast", "agust", "august", "aug"),
    9: ("ستمبر", "ستمير", "sitambar", "sitamber", "september", "sept", "sep"),
    10: ("اکتوبر", "اکتو بر", "aktoobar", "aktubar", "aktobar", "october", "oct"),
    11: ("نومبر", "نومبر", "navambar", "nomber", "novambar", "november", "nov"),
    12: ("دسمبر", "ڈسمبر", "disambar", "disember", "december", "dec"),
}
_MONTHS: dict[str, int] = {
    name.translate(_LETTER_FOLD): num
    for num, names in _MONTH_NAMES.items()
    for name in names
}


class DateParse(BaseModel):
    model_config = ConfigDict(frozen=True)

    iso: str | None
    raw_text: str


def format_iso(d: datetime.date) -> str:
    """Write a date as YYYY-MM-DD with a four-digit year."""
    return f"{d.year:04d}-{d.month:02d}-{d.day:02d}"


def _is_num(token: str) -> bool:
    return _NUMBER.fullmatch(token) is not None


def _pick_ymd(tokens: list[str], default_year: int | None) -> tuple[int, int, int] | None:
    """Return (year, month, day) from tokens, or None when not recognisable."""
    if not tokens or len(tokens) > 3:
        return None
    if all(_is_num(t) for t in tokens):
        if len(tokens) == 3 and len(tokens[0]) == 4:
            return int(tokens[0]), int(tokens[1]), int(tokens[2])
        if len(tokens) == 3 and len(tokens[2]) == 4:
            return int(tokens[2]), int(tokens[1]), int(tokens[0])
        if len(tokens) == 2:
            day, month, year = tokens[0], tokens[1], None
        else:
            return None
    else:
        named = [i for i, t in enumerate(tokens) if t in _MONTHS]
        others = [t for i, t in enumerate(tokens) if i not in named]
        if len(named) != 1 or len(tokens) < 2 or not all(_is_num(t) for t in others):
            return None
        pos = named[0]
        if pos == 0:
            day, year = others[0], (others[1] if len(others) > 1 else None)
        elif pos == 1 and len(tokens) <= 3:
            day, year = others[0], (others[1] if len(others) > 1 else None)
        else:
            return None
        month = str(_MONTHS[tokens[pos]])
    if len(day) > 2 or len(month) > 2:
        return None
    if year is None:
        if default_year is None:
            return None
        return default_year, int(month), int(day)
    if len(year) != 4:
        return None
    return int(year), int(month), int(day)


def _short_year_ymd(cleaned: str) -> tuple[int, int, int] | None:
    """(year, month, day) for D/M/YY or D-M-YY, else None. Other two-digit years stay unclear."""
    match = _SHORT_YEAR.fullmatch(cleaned)
    if match is None:
        return None
    day, _, month, yy = match.groups()
    return SHORT_YEAR_CENTURY + int(yy), int(month), int(day)


def parse_date_text(text: str | None, default_year: int | None = None) -> DateParse:
    """Parse a date string to ISO. Unclear gives iso=None; never raises."""
    raw = text if isinstance(text, str) else ""
    unclear = DateParse(iso=None, raw_text=raw)
    try:
        cleaned = normalise_digits(raw).lower().strip().translate(_LETTER_FOLD)
        if not cleaned:
            return unclear
        ymd = _short_year_ymd(cleaned)
        if ymd is None:
            tokens = [t for t in _SEPARATORS.split(cleaned) if t]
            ymd = _pick_ymd(tokens, default_year)
        if ymd is None:
            return unclear
        year, month, day = ymd
        return DateParse(iso=format_iso(datetime.date(year, month, day)), raw_text=raw)
    except Exception:  # ValueError for bad calendar dates; anything else stays unclear
        return unclear
