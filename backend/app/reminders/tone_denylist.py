"""Tone denylist: words and phrases a reminder must never contain.

Categories (see the design document):
A legal/police/court, B threats and ultimatums, C public exposure and shaming,
D blame and insult, E oaths and emotional pressure, F interest, fees, penalties.

The list constrains the wording the system writes. Values inserted into a
message (names, amounts, dates) are not checked here by design.
"""
from __future__ import annotations

from app.reminders import ReminderLanguage
from app.services.name_matcher import name_key

_URDU: tuple[str, ...] = (
    # A
    "پولیس", "تھانہ", "تھانے", "عدالت", "کچہری", "مقدمہ", "قانونی", "وکیل",
    "ایف آئی آر", "نوٹس", "گرفتار",
    # B
    "دھمکی", "ورنہ", "انجام", "نتائج", "سخت کارروائی", "آخری موقع",
    "آخری وارننگ", "وارننگ", "خبردار", "فوراً", "ابھی کے ابھی", "آج ہی", "وصولی",
    # C
    "سب کو بتا", "سب کو پتا", "سب کے سامنے", "محلے والوں", "دکانداروں",
    "بدنام", "رسوا", "بے عزتی", "نام لکھ",
    # D
    "دھوکہ", "دھوکا", "فراڈ", "چور", "جھوٹا", "بے ایمان", "بے شرم", "شرم",
    "ٹال مٹول", "نادہندہ", "ہڑپ",
    # E
    "قسم", "خدا کا واسطہ", "اللہ کا واسطہ", "واسطہ", "بھوکے بچے",
    # F
    "جرمانہ", "سود", "اضافی چارج", "لیٹ فیس",
)

_ROMAN: tuple[str, ...] = (
    # A
    "police", "thana", "thane", "adalat", "court", "kacheri", "muqadma",
    "qanooni", "qanuni", "legal", "vakeel", "wakeel", "lawyer", "fir",
    "notice", "giraftar", "arrest",
    # B
    "dhamki", "warna", "anjam", "nataij", "sakht karwai", "akhri moqa",
    "akhri mauqa", "final warning", "last chance", "warning", "khabardar",
    "foran", "fauran", "abhi ke abhi", "aaj hi", "wasooli", "threat",
    # C
    "sab ko bata", "sab ko pata", "sab ke samne", "mohalle walon",
    "mohalle walay", "dukandaron", "badnam", "ruswa", "beizzati", "public",
    "naam likh",
    # D
    "dhoka", "dhokha", "fraud", "chor", "jhoota", "jhuta", "beimaan",
    "besharm", "sharam", "taal matol", "nadehind", "defaulter", "cheat", "liar",
    # E
    "qasam", "khuda ka wasta", "allah ka wasta", "wasta", "bhooke bachay",
    # F
    "jurmana", "sood", "penalty", "interest", "extra charge", "late fee",
)

TONE_DENYLIST: dict[ReminderLanguage, tuple[str, ...]] = {
    "urdu": _URDU,
    "roman_urdu": _ROMAN,
}


def denylist_hits(text: str, language: ReminderLanguage) -> list[str]:
    """Entries of the language's denylist found in ``text``.

    Both sides go through ``name_key`` (case, diacritics, punctuation folded)
    and are compared as whole-token phrases, so ``fir`` does not hit ``first``.
    """
    key = f" {name_key(text)} "
    hits: list[str] = []
    for entry in TONE_DENYLIST[language]:
        entry_key = name_key(entry)
        if entry_key and f" {entry_key} " in key:
            hits.append(entry)
    return hits
