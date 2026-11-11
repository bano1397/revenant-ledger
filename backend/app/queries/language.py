"""Choose the answer language of a Query (Req 9.5)."""

from __future__ import annotations

from app.queries.intent import Family

_ARABIC_RANGES = (
    (0x0600, 0x06FF),
    (0x0750, 0x077F),
    (0xFB50, 0xFDFF),
    (0xFE70, 0xFEFF),
)


def _is_arabic_script(ch: str) -> bool:
    cp = ord(ch)
    return any(lo <= cp <= hi for lo, hi in _ARABIC_RANGES)


def _is_latin(ch: str) -> bool:
    return ("A" <= ch <= "Z") or ("a" <= ch <= "z") or 0x00C0 <= ord(ch) <= 0x024F


def choose_answer_language(transcript: str, family: Family | None) -> Family:
    """`urdu` if Arabic-script letters outnumber Latin letters, `roman_urdu`
    if not and the matched grammar family is Roman Urdu, else `english`."""
    urdu = sum(1 for c in transcript if c.isalpha() and _is_arabic_script(c))
    latin = sum(1 for c in transcript if c.isalpha() and _is_latin(c))
    if urdu > latin:
        return "urdu"
    if family == "roman_urdu":
        return "roman_urdu"
    return "english"
