"""Tests for the tone denylist (task 3.11)."""
from __future__ import annotations

import pytest

from app.reminders.message_templates import PLACEHOLDER_RE, TEMPLATES
from app.reminders.tone_denylist import TONE_DENYLIST, denylist_hits

LANGUAGES = ("urdu", "roman_urdu")


def _entries():
    return [(lang, e) for lang in LANGUAGES for e in TONE_DENYLIST[lang]]


@pytest.mark.parametrize("language,entry", _entries())
def test_every_entry_is_detected(language, entry):
    assert entry in denylist_hits(f"Please note: {entry} today", language)


@pytest.mark.parametrize("entry", ["POLICE", "Police", "pOlIcE"])
def test_case_is_ignored(entry):
    assert "police" in denylist_hits(f"{entry}!", "roman_urdu")


def test_whole_token_matching():
    assert denylist_hits("first Firoz", "roman_urdu") == []
    assert "fir" in denylist_hits("they filed a FIR.", "roman_urdu")


def test_urdu_diacritics_ignored():
    assert "قسم" in denylist_hits("قَسم", "urdu")


@pytest.mark.parametrize("language", LANGUAGES)
def test_templates_contain_no_entry(language):
    tpl = TEMPLATES[language]
    text = " ".join(
        PLACEHOLDER_RE.sub("", getattr(tpl, n))
        for n in ("greeting", "fact", "proof", "ask", "closing", "sign_off")
    )
    assert denylist_hits(text, language) == []


def test_each_language_has_all_six_categories_populated():
    for language in LANGUAGES:
        entries = TONE_DENYLIST[language]
        for sample in ("پولیس" if language == "urdu" else "police",
                       "دھمکی" if language == "urdu" else "dhamki",
                       "بدنام" if language == "urdu" else "badnam",
                       "دھوکہ" if language == "urdu" else "fraud",
                       "قسم" if language == "urdu" else "qasam",
                       "جرمانہ" if language == "urdu" else "penalty"):
            assert sample in entries
