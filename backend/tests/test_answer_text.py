"""Tests for queries/answer_text.py (structure and values, not exact prose)."""
from __future__ import annotations

import re

import pytest

from app.queries import answer_text as at
from app.reminders.bidi import FSI, PDI

PLACEHOLDER = re.compile(r"\{(\w+)\}")


def test_every_situation_exists_in_all_languages():
    for situation, by_lang in at.TEXTS.items():
        assert set(by_lang) == set(at.LANGUAGES), situation
        assert all(text.strip() for text in by_lang.values())


def test_placeholders_match_across_languages():
    for situation, by_lang in at.TEXTS.items():
        sets = {lang: set(PLACEHOLDER.findall(t)) for lang, t in by_lang.items()}
        assert len({frozenset(s) for s in sets.values()}) == 1, situation


@pytest.mark.parametrize("language,marker,quotes", [
    ("urdu", "«", 3), ("roman_urdu", '"', 6), ("english", '"', 6),
])
def test_not_understood_has_exactly_three_examples(language, marker, quotes):
    text = at.not_understood(language)
    assert text.count(marker) == quotes


def test_advance_is_positive_rupee_text():
    for lang in at.LANGUAGES:
        text = at.paid_in_advance(lang, "Ahmed", -125000)
        assert "Rs. 1,250" in text
        assert "-" not in text


def test_nothing_due_text():
    assert at.nothing_due("english", "Ali") == "Ali has nothing due."


def test_owes_has_amount_and_display_date():
    en = at.customer_owes("english", "Ahmed", 125050, "2026-10-03")
    assert en == "Ahmed owes Rs. 1,250.50. The oldest unpaid date is 3 October 2026."
    ur = at.customer_owes("urdu", "احمد", 125000, "2026-10-03")
    assert f"{FSI}Rs. 1,250{PDI}" in ur
    assert f"{FSI}3 اکتوبر 2026{PDI}" in ur
    assert "2026-10-03" not in ur


def test_name_isolated_when_opposite_direction():
    assert f"{FSI}Ahmed{PDI}" in at.nothing_due("urdu", "Ahmed")
    assert f"{FSI}احمد{PDI}" in at.nothing_due("roman_urdu", "احمد")
    assert FSI not in at.nothing_due("english", "Ahmed")


def test_total_and_oldest_lists():
    assert at.total_outstanding("english", 500000, 3) == \
        "A total of Rs. 5,000 is owed by 3 customers."
    out = at.oldest_debts("english", [("Ali", 10000, 40), ("Sara", 5050, 12)])
    assert out.split("\n") == ["Oldest debts:", "Ali: Rs. 100, 40 days", "Sara: Rs. 50.50, 12 days"]
    assert at.oldest_debts("roman_urdu", []) == "Kisi ka udhaar baqi nahin hai."


def test_choose_and_no_customer_have_no_figures():
    for lang in at.LANGUAGES:
        assert not re.search(r"\d", at.choose_customer(lang))
        assert not re.search(r"\d", at.no_customer(lang))
