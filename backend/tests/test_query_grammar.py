"""Tests for queries/intent.py and queries/grammar.py (Req 8.1-8.3, 8.5, 8.7)."""
import pytest
from hypothesis import given, strategies as st

from app.queries.grammar import BAQI, CLASS_OF, HAI, KITNA, PATTERNS, UDHAAR
from app.queries.intent import Intent
from app.services.name_matcher import name_key


@pytest.mark.parametrize(
    "symbol, members",
    [
        (UDHAAR, ["udhar", "udhaar", "ادھار", "اُدھار"]),
        (BAQI, ["baqi", "bakaya", "باقی", "بقایا"]),
        (KITNA, ["kitna", "kitni", "کتنا", "کتنی"]),
        (HAI, ["hai", "he", "hy", "ہے"]),
    ],
)
def test_class_members_map_to_symbol(symbol, members):
    for m in members:
        assert CLASS_OF[name_key(m)] == symbol


def _has(kind, family, prefix, suffix, has_name):
    return any(
        (p.kind, p.family, p.prefix, p.suffix, p.has_name)
        == (kind, family, tuple(prefix), tuple(suffix), has_name)
        for p in PATTERNS
    )


def test_balance_patterns_present():
    b = "customer_balance"
    assert _has(b, "roman_urdu", [], ["ka", KITNA, UDHAAR, HAI], True)
    assert _has(b, "roman_urdu", [], ["ka", KITNA, BAQI, HAI], True)
    assert _has(b, "roman_urdu", [], ["ka", "balance", KITNA, HAI], True)
    assert _has(b, "roman_urdu", [], ["ka", "hisaab"], True)
    assert _has(b, "roman_urdu", [], ["se", KITNA, "lena", HAI], True)
    assert _has(b, "urdu", [], [name_key("کا"), KITNA, UDHAAR, HAI], True)
    assert _has(b, "urdu", [], [name_key("کا"), name_key("حساب")], True)
    assert _has(b, "english", ["how", "much", "does"], ["owe", "me"], True)
    assert _has(b, "english", ["how", "much", "does"], ["owe"], True)
    assert _has(b, "english", [], ["balance"], True)
    assert _has(b, "english", ["what", "does"], ["owe"], True)


def test_no_name_patterns_present():
    t, o = "total_outstanding", "top_overdue"
    assert _has(t, "roman_urdu", ["kul", KITNA, UDHAAR, HAI], [], False)
    assert _has(t, "roman_urdu", ["total", BAQI], [], False)
    assert _has(t, "english", ["total", "outstanding"], [], False)
    assert _has(t, "english", ["how", "much", "is", "owed", "in", "total"], [], False)
    assert _has(o, "roman_urdu", ["sab", "se", "purana", UDHAAR], [], False)
    assert _has(o, "roman_urdu", ["kis", "ka", UDHAAR, "sab", "se", "purana", HAI], [], False)
    assert _has(o, "english", ["oldest", "debts"], [], False)
    assert _has(o, "english", ["who", "owes", "the", "longest"], [], False)
    assert len([p for p in PATTERNS if p.kind == "total_outstanding"]) == 6
    assert len([p for p in PATTERNS if p.kind == "top_overdue"]) == 5
    assert len([p for p in PATTERNS if p.kind == "customer_balance"]) == 13


def test_patterns_are_normalised_tokens():
    for p in PATTERNS:
        for tok in p.prefix + p.suffix:
            assert tok in (UDHAAR, BAQI, KITNA, HAI) or tok == name_key(tok)


@pytest.mark.parametrize("name", ["", "  ", "?!"])
def test_balance_rejects_empty_name(name):
    with pytest.raises(ValueError):
        Intent.balance(name)


@given(st.text(min_size=1, max_size=30))
def test_balance_name_is_fixed_point(raw):
    try:
        intent = Intent.balance(raw)
    except ValueError:
        return
    assert intent.kind == "customer_balance"
    assert name_key(intent.customer_name) == intent.customer_name
