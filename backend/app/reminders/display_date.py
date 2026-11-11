"""Display_Date: human-readable dates for reminder message text.

Pure functions of the integer day, month and year with fixed month tables.
No ``strftime`` and no ``locale``, so the result never depends on the process.
"""
from __future__ import annotations

import re
from datetime import date

from app.reminders import ReminderLanguage

MONTHS_EN: tuple[str, ...] = (
    "January", "February", "March", "April", "May", "June", "July",
    "August", "September", "October", "November", "December",
)
MONTHS_UR: tuple[str, ...] = (
    "جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون",
    "جولائی", "اگست", "ستمبر", "اکتوبر", "نومبر", "دسمبر",
)

_PATTERN = re.compile(r"([1-9][0-9]?) (\S+) ([0-9]{4})", re.ASCII)


def _months(language: ReminderLanguage) -> tuple[str, ...]:
    return MONTHS_UR if language == "urdu" else MONTHS_EN


def format_display_date(d: date, language: ReminderLanguage) -> str:
    """Return e.g. ``3 October 2026`` or ``3 اکتوبر 2026`` (ASCII digits)."""
    return f"{d.day:d} {_months(language)[d.month - 1]} {d.year:04d}"


def parse_display_date(text: str, language: ReminderLanguage) -> date:
    """Inverse of :func:`format_display_date`; raises ``ValueError`` otherwise."""
    m = _PATTERN.fullmatch(text)
    if m is None:
        raise ValueError("not a display date")
    months = _months(language)
    if m[2] not in months:
        raise ValueError("unknown month name")
    return date(int(m[3]), months.index(m[2]) + 1, int(m[1]))
