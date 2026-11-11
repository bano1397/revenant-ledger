from app.queries.acceptance import accept_extracted
from app.queries.intent import Intent
from app.services.name_matcher import name_key

T = name_key("Ahmed ka kitna baqi hai?")


def test_valid_balance_accepted_with_normalised_name():
    got = accept_extracted(Intent("customer_balance", "AHMED"), T)
    assert got == Intent("customer_balance", name_key("ahmed"))


def test_other_kinds_accepted():
    for kind in ("total_outstanding", "top_overdue", "unknown"):
        assert accept_extracted(Intent(kind), T) == Intent(kind)


def test_invented_name_rejected():
    assert accept_extracted(Intent("customer_balance", "bilal"), T) is None


def test_name_inside_another_word_rejected():
    assert accept_extracted(Intent("customer_balance", "ahme"), T) is None


def test_name_for_non_balance_kind_rejected():
    assert accept_extracted(Intent("total_outstanding", "ahmed"), T) is None


def test_missing_or_empty_name_rejected():
    assert accept_extracted(Intent("customer_balance", None), T) is None
    assert accept_extracted(Intent("customer_balance", "  "), T) is None


def test_non_intent_objects_rejected():
    for bad in ({"kind": "unknown", "customer_name": None}, "unknown", None, 5):
        assert accept_extracted(bad, T) is None


def test_invalid_kind_rejected():
    assert accept_extracted(Intent("bogus", None), T) is None  # type: ignore[arg-type]


def test_non_string_name_rejected():
    assert accept_extracted(Intent("customer_balance", 5), T) is None  # type: ignore[arg-type]
