from hypothesis import given, strategies as st

from app.queries.language import choose_answer_language


def test_urdu_script_gives_urdu():
    assert choose_answer_language("احمد کا کتنا ادھار ہے؟", "urdu") == "urdu"


def test_roman_urdu_family():
    assert choose_answer_language("Ahmed ka kitna baqi hai", "roman_urdu") == "roman_urdu"


def test_english_family():
    assert choose_answer_language("how much does Ahmed owe", "english") == "english"


def test_equal_count_is_not_urdu():
    assert choose_answer_language("abc ابج", None) == "english"
    assert choose_answer_language("abc ابج", "roman_urdu") == "roman_urdu"


def test_unknown_latin_gives_english():
    assert choose_answer_language("blah blah", None) == "english"


@given(st.text(max_size=100))
def test_always_a_valid_language(text):
    assert choose_answer_language(text, None) in {"urdu", "roman_urdu", "english"}
