"""Structure tests for the reminder Message_Templates (task 3.10)."""
from __future__ import annotations

import re

import pytest

from app.reminders.message_templates import (
    MAX_TEMPLATE_CHARS,
    PLACEHOLDER_RE,
    TEMPLATES,
    TemplateError,
    template_for,
)

LANGS = ("urdu", "roman_urdu")
EXPECTED = {
    "greeting": {"customer_name"},
    "fact": {"amount", "display_date"},
    "proof": set(),
    "ask": set(),
    "closing": set(),
    "sign_off": {"shop_name"},
}


def test_only_two_languages():
    assert set(TEMPLATES) == set(LANGS)


@pytest.mark.parametrize("lang", LANGS)
def test_each_placeholder_once_in_right_part(lang):
    t = TEMPLATES[lang]
    found = []
    for part, expected in EXPECTED.items():
        names = PLACEHOLDER_RE.findall(getattr(t, part))
        assert set(names) == expected
        assert len(names) == len(expected)
        found += names
    assert sorted(found) == sorted(["customer_name", "amount", "display_date", "shop_name"])


@pytest.mark.parametrize("lang", LANGS)
def test_length_and_no_iso_date(lang):
    t = TEMPLATES[lang]
    total = sum(len(getattr(t, p)) for p in EXPECTED)
    assert total <= MAX_TEMPLATE_CHARS
    for p in EXPECTED:
        assert not re.search(r"\d{4}-\d{2}-\d{2}", getattr(t, p))


def test_approved_wording_samples():
    assert TEMPLATES["roman_urdu"].greeting == "Assalam o Alaikum {customer_name},"
    assert TEMPLATES["urdu"].greeting == "السلام علیکم {customer_name}،"
    assert TEMPLATES["roman_urdu"].closing == "Aap ke taawun ka shukriya."
    assert TEMPLATES["urdu"].closing == "آپ کے تعاون کا شکریہ۔"


def test_template_for_missing_language():
    assert template_for("urdu") is TEMPLATES["urdu"]
    with pytest.raises(TemplateError):
        template_for("english")


# ---------------------------------------------------------------- rendering (task 3.12)
from app.reminders.bidi import FSI, PDI  # noqa: E402
from app.reminders.message_builder import build_message  # noqa: E402


def _b(lang, name="Ahmed", paisa=125000, d="2026-10-03", shop=None, proof=False):
    return build_message(
        lang, customer_name=name, amount_paisa=paisa, oldest_unpaid_date=d,
        shop_name=shop, include_proof_sentence=proof,
    )


def _iso(s: str) -> str:
    return f"{FSI}{s}{PDI}"


def test_example1_roman_urdu_byte_for_byte():
    m = _b("roman_urdu", shop="Bismillah Kiryana Store", proof=True)
    assert m.text == (
        "Assalam o Alaikum Ahmed,\n\n"
        "Hamare khate ke mutabiq aap ke zimme Rs. 1,250 baqi hain, jin mein sab se purana "
        "hisaab 3 October 2026 ka hai. Hawale ke liye hamare khate ke safhe ki tasveer saath "
        "shamil hai. Jab aapko suhulat ho, meherbani karke yeh raqam ada kar dijiye.\n\n"
        "Aap ke taawun ka shukriya.\nBismillah Kiryana Store"
    )


def test_example1_urdu_byte_for_byte():
    m = _b("urdu", shop="Bismillah Kiryana Store", proof=True)
    assert m.text == (
        f"السلام علیکم {_iso('Ahmed')}،\n\n"
        f"ہمارے کھاتے کے مطابق آپ کے ذمے {_iso('Rs. 1,250')} باقی ہیں، جن میں سب سے پرانا حساب "
        f"{_iso('3 اکتوبر 2026')} کا ہے۔ حوالے کے لیے ہمارے کھاتے کے صفحے کی تصویر ساتھ شامل ہے۔ "
        "جب آپ کو سہولت ہو، براہِ مہربانی یہ رقم ادا کر دیجیے۔\n\n"
        f"آپ کے تعاون کا شکریہ۔\n{_iso('Bismillah Kiryana Store')}"
    )


def test_example2_urdu_name_no_shop_no_proof():
    u = _b("urdu", name="احمد علی", paisa=1205050, d="2026-11-02")
    assert u.text == (
        "السلام علیکم احمد علی،\n\n"
        f"ہمارے کھاتے کے مطابق آپ کے ذمے {_iso('Rs. 12,050.50')} باقی ہیں، جن میں سب سے پرانا حساب "
        f"{_iso('2 نومبر 2026')} کا ہے۔ جب آپ کو سہولت ہو، براہِ مہربانی یہ رقم ادا کر دیجیے۔\n\n"
        "آپ کے تعاون کا شکریہ۔"
    )
    r = _b("roman_urdu", name="احمد علی", paisa=1205050, d="2026-11-02")
    assert r.text == (
        f"Assalam o Alaikum {_iso('احمد علی')},\n\n"
        "Hamare khate ke mutabiq aap ke zimme Rs. 12,050.50 baqi hain, jin mein sab se purana "
        "hisaab 2 November 2026 ka hai. Jab aapko suhulat ho, meherbani karke yeh raqam ada kar dijiye.\n\n"
        "Aap ke taawun ka shukriya."
    )


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("shop", [None, "Shop"])
@pytest.mark.parametrize("proof", [False, True])
def test_variants_toggle_only_optional_lines(lang, shop, proof):
    t = TEMPLATES[lang]
    text = _b(lang, shop=shop, proof=proof).text
    assert (t.proof in text) is proof
    assert text.rstrip(PDI).endswith("Shop") is (shop is not None)
    assert text.count("\n\n") == 2
    assert (text.count("\n") - 4 == 1) is (shop is not None)


@pytest.mark.parametrize("lang", LANGS)
def test_no_iso_date_and_ascii_digits(lang):
    text = _b(lang).text
    assert not re.search(r"\d{4}-\d{2}-\d{2}", text)
    assert not re.search("[۰-۹٠-٩]", text)
    assert "Rs. 1,250" in text
    assert ("3 اکتوبر 2026" if lang == "urdu" else "3 October 2026") in text


def test_name_isolates_only_when_opposite_script():
    assert _iso("Ahmed") in _b("urdu").text
    assert _iso("احمد") in _b("roman_urdu", name="احمد").text
    assert FSI not in _b("roman_urdu").text
    assert FSI + "احمد" not in _b("urdu", name="احمد").text


@pytest.mark.parametrize("lang", LANGS)
def test_inserted_values_listed_and_present(lang):
    m = _b(lang, shop="Shop")
    assert len(m.inserted) == 4
    for v in m.inserted:
        assert v in m.text


@pytest.mark.parametrize("lang", LANGS)
def test_no_phone_notes_or_page_id_leak(lang):
    text = _b(lang).text
    for bad in ("923", "page:", "row", "manual"):
        assert bad not in text


@pytest.mark.parametrize("lang", LANGS)
def test_no_truncation_of_long_values(lang):
    name, shop = "ن" * 100, "S" * 100
    text = _b(lang, name=name, shop=shop).text
    assert name in text and shop in text


@pytest.mark.parametrize("lang", LANGS)
def test_empty_values_raise(lang):
    with pytest.raises(TemplateError):
        _b(lang, name="")
    with pytest.raises(TemplateError):
        _b(lang, shop="")


def test_missing_language_raises():
    with pytest.raises(TemplateError):
        _b("english")
