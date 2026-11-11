"""Vocabulary classes and the pattern table of the Query_Grammar (Req 8.1-8.5).

All tokens are compared after ``name_key``. Class symbols are upper case; the
parser maps every vocabulary spelling to its symbol before matching.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.queries.intent import Family, IntentKind
from app.services.name_matcher import name_key

UDHAAR = "UDHAAR"
BAQI = "BAQI"
KITNA = "KITNA"
HAI = "HAI"

_CLASS_MEMBERS: dict[str, tuple[str, ...]] = {
    UDHAAR: ("udhar", "udhaar", "ادھار", "اُدھار"),
    BAQI: ("baqi", "bakaya", "باقی", "بقایا"),
    KITNA: ("kitna", "kitni", "کتنا", "کتنی"),
    HAI: ("hai", "he", "hy", "ہے"),
}

# Name_Key-normalised member -> class symbol.
CLASS_OF: dict[str, str] = {name_key(m): sym for sym, ms in _CLASS_MEMBERS.items() for m in ms}


@dataclass(frozen=True)
class Pattern:
    kind: IntentKind
    family: Family
    prefix: tuple[str, ...]
    suffix: tuple[str, ...]
    has_name: bool


def _toks(text: str) -> tuple[str, ...]:
    out: list[str] = []
    for word in text.split():
        if word in (UDHAAR, BAQI, KITNA, HAI):
            out.append(word)
        else:
            out.extend(name_key(word).split())
    return tuple(out)


def _p(kind: IntentKind, family: Family, spec: str) -> Pattern:
    if "N" in spec.split():
        left, right = spec.split(" N ") if " N " in spec else (
            ("", spec[2:]) if spec.startswith("N ") else (spec[:-2], "")
        )
        return Pattern(kind, family, _toks(left), _toks(right), True)
    return Pattern(kind, family, _toks(spec), (), False)


_BAL = "customer_balance"
_TOT = "total_outstanding"
_TOP = "top_overdue"

PATTERNS: tuple[Pattern, ...] = (
    # customer_balance, Roman Urdu
    _p(_BAL, "roman_urdu", f"N ka {KITNA} {UDHAAR} {HAI}"),
    _p(_BAL, "roman_urdu", f"N ka {KITNA} {BAQI} {HAI}"),
    _p(_BAL, "roman_urdu", f"N ka balance {KITNA} {HAI}"),
    _p(_BAL, "roman_urdu", "N ka hisaab"),
    _p(_BAL, "roman_urdu", f"N se {KITNA} lena {HAI}"),
    # customer_balance, Urdu script
    _p(_BAL, "urdu", f"N کا {KITNA} {UDHAAR} {HAI}"),
    _p(_BAL, "urdu", f"N کا {KITNA} {BAQI} {HAI}"),
    _p(_BAL, "urdu", "N کا حساب"),
    _p(_BAL, "urdu", f"N سے {KITNA} لینا {HAI}"),
    # customer_balance, English
    _p(_BAL, "english", "how much does N owe me"),
    _p(_BAL, "english", "how much does N owe"),
    _p(_BAL, "english", "N balance"),
    _p(_BAL, "english", "what does N owe"),
    # total_outstanding
    _p(_TOT, "roman_urdu", f"kul {KITNA} {UDHAAR} {HAI}"),
    _p(_TOT, "roman_urdu", f"total {BAQI}"),
    _p(_TOT, "urdu", f"سب کا کل {UDHAAR}"),
    _p(_TOT, "urdu", f"کل {KITNA} {UDHAAR} {HAI}"),
    _p(_TOT, "english", "total outstanding"),
    _p(_TOT, "english", "how much is owed in total"),
    # top_overdue
    _p(_TOP, "roman_urdu", f"sab se purana {UDHAAR}"),
    _p(_TOP, "roman_urdu", f"kis ka {UDHAAR} sab se purana {HAI}"),
    _p(_TOP, "urdu", f"سب سے پرانا {UDHAAR}"),
    _p(_TOP, "english", "oldest debts"),
    _p(_TOP, "english", "who owes the longest"),
)
