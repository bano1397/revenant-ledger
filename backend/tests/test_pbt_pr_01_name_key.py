"""PBT-PR-1 / Property 1: Name_Key is idempotent and ignores presentation differences.

**Validates: Requirements 4.1, 4.2, 4.4**
"""
from __future__ import annotations

from hypothesis import given, settings, strategies as st

from app.services.name_matcher import name_key

URDU_LETTERS = "ابپتٹثجچحخدڈذرڑزسشصضطظعغفقکگلمنوہھیے" "ءآئۓ"
LATIN_LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
NAME_CHARS = URDU_LETTERS + LATIN_LETTERS + "ی" "ک" "ہ" "ا"

ZERO_WIDTH = ["\u200b", "\u200c", "\u200d", "\u2060", "\ufeff"]
TATWEEL = "\u0640"
DIACRITICS = [chr(c) for c in range(0x064B, 0x0653)] + ["\u0670"]
INVISIBLE = ZERO_WIDTH + [TATWEEL] + DIACRITICS

VARIANTS = {
    "ی": ["ی", "ي", "ى"],
    "ک": ["ک", "ك"],
    "ہ": ["ہ", "ه"],
    "ا": ["ا", "أ", "إ"],
}

words = st.text(alphabet=NAME_CHARS, min_size=1, max_size=8)
names = st.lists(words, min_size=1, max_size=4).map(" ".join)


@st.composite
def presentation_pair(draw) -> tuple[str, str]:
    """A name and a presentation-only variant of it."""
    name = draw(names)
    out: list[str] = []
    for ch in name:
        if ch == " ":
            out.append(draw(st.sampled_from([" ", "  ", " \t ", " \n"])))
            if draw(st.booleans()):
                out.append(draw(st.sampled_from([".", ",", "-", "'", "،", "!"])))
                out.append(" ")
            continue
        for _ in range(draw(st.integers(0, 2))):
            out.append(draw(st.sampled_from(INVISIBLE)))
        if ch in VARIANTS:
            ch = draw(st.sampled_from(VARIANTS[ch]))
        elif ch.isascii() and draw(st.booleans()):
            ch = ch.swapcase()
        out.append(ch)
    if draw(st.booleans()):
        out.insert(0, draw(st.sampled_from(["(", "  ", ".", "\u200b"])))
    if draw(st.booleans()):
        out.append(draw(st.sampled_from([")", " ", ".", "  !"])))
    return name, "".join(out)


@settings(max_examples=200, deadline=None)
@given(st.text(max_size=40))
def test_name_key_idempotent(s: str) -> None:
    k = name_key(s)
    assert name_key(k) == k


@settings(max_examples=300, deadline=None)
@given(presentation_pair())
def test_name_key_ignores_presentation(pair: tuple[str, str]) -> None:
    name, variant = pair
    assert name_key(variant) == name_key(name)


def test_examples() -> None:
    assert name_key("علي") == name_key("علی")
    assert name_key("كريم") == name_key("کریم")
    assert name_key("  ALI,  Khan. ") == name_key("ali khan")
    assert name_key("اح\u0640مد\u200b") == name_key("احمد")


def test_roman_urdu_variant_groups() -> None:
    assert (
        name_key("Mohammad")
        == name_key("Muhammed")
        == name_key("Mohamed")
        == name_key("Muhammad")
    )
    assert name_key("Hussein") == name_key("Husain") == name_key("Hussain")
    assert name_key("Ahmed") == name_key("Ahmad")
    assert name_key("Aly") == name_key("Ali")
    assert name_key("Khaan") == name_key("Khan")


def test_alina_untouched() -> None:
    assert name_key("Alina") == "alina"


def test_urdu_digits_converted() -> None:
    assert name_key("علی ۱۲۳") == name_key("علی 123")
    assert name_key("علی ٤٥") == name_key("علی 45")


def test_composed_letters_stable() -> None:
    for s in ("آمنہ", "مؤذن", "\u0627\u0653منہ", "\u0648\u0654ذن"):
        k = name_key(s)
        assert name_key(k) == k
    assert name_key("آمنہ") == name_key("\u0627\u0653منہ")
    assert name_key("مؤذن") == name_key("\u0645\u0648\u0654\u0630\u0646")
