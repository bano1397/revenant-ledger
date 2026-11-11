"""Unit tests for the Query_Formatter (Req 8.10)."""
import pytest

from app.queries.fallback_parser import FallbackParser
from app.queries.intent import Intent
from app.queries.query_formatter import format_intent

LANGS = ("roman_urdu", "urdu", "english")


def test_canonical_outputs_for_fixed_name():
    i = Intent.balance("Ahmed")
    # name_key folds "Ahmed" to "ahmad"
    assert format_intent(i, "roman_urdu") == "ahmad ka kitna udhaar hai"
    assert format_intent(i, "urdu") == "ahmad کا کتنا ادھار ہے"
    assert format_intent(i, "english") == "how much does ahmad owe"
    t = Intent("total_outstanding")
    assert format_intent(t, "roman_urdu") == "kul kitna udhaar hai"
    assert format_intent(t, "urdu") == "کل کتنا ادھار ہے"
    assert format_intent(t, "english") == "total outstanding"
    o = Intent("top_overdue")
    assert format_intent(o, "roman_urdu") == "sab se purana udhaar"
    assert format_intent(o, "urdu") == "سب سے پرانا ادھار"
    assert format_intent(o, "english") == "oldest debts"


@pytest.mark.parametrize("lang", LANGS)
def test_unknown_raises(lang):
    with pytest.raises(ValueError):
        format_intent(Intent("unknown"), lang)


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("name", ["Ahmed", "احمد علی", "ka hai", "owe me", "hai ka kitna"])
def test_round_trip_names(lang, name):
    i = Intent.balance(name)
    assert FallbackParser().extract(format_intent(i, lang)) == i


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("kind", ["total_outstanding", "top_overdue"])
def test_round_trip_fixed(lang, kind):
    i = Intent(kind)
    assert FallbackParser().extract(format_intent(i, lang)) == i
