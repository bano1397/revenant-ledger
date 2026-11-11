from app.reminders.bidi import FSI, PDI, has_direction, isolate_always, isolate_if_opposite


def test_latin_name_wrapped_in_urdu():
    assert isolate_if_opposite("Ahmed", "urdu") == f"{FSI}Ahmed{PDI}"


def test_urdu_name_wrapped_in_roman_urdu():
    assert isolate_if_opposite("احمد", "roman_urdu") == f"{FSI}احمد{PDI}"


def test_same_direction_not_wrapped():
    assert isolate_if_opposite("احمد", "urdu") == "احمد"
    assert isolate_if_opposite("Ahmed", "roman_urdu") == "Ahmed"


def test_digits_only_not_wrapped():
    assert isolate_if_opposite("123", "urdu") == "123"
    assert isolate_if_opposite("123", "roman_urdu") == "123"


def test_isolate_always_wraps_and_roundtrips():
    value = "Rs. 1,250"
    wrapped = isolate_always(value)
    assert wrapped == f"{FSI}{value}{PDI}"
    assert wrapped.removeprefix(FSI).removesuffix(PDI) == value


def test_has_direction():
    assert has_direction("abc", rtl=False)
    assert not has_direction("abc", rtl=True)
    assert has_direction("احمد", rtl=True)
    assert not has_direction("", rtl=True)
