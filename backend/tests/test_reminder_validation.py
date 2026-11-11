import pytest
from fastapi import HTTPException

from app.reminders.validation import (
    reject_bad_money_fields,
    validate_draft_body,
    validate_language,
    validate_message_text,
    validate_status_filter,
)


def code(exc_info) -> str:
    return exc_info.value.detail["error_code"]


def test_money_float_string_bool_rejected():
    for bad in (1.5, "100", True):
        with pytest.raises(HTTPException) as e:
            reject_bad_money_fields({"balance_paisa": bad})
        assert code(e) == "VALIDATION_ERROR"
        assert e.value.status_code == 422


def test_money_int_and_other_keys_ignored():
    reject_bad_money_fields({"balance_paisa": 100, "note": 1.5})
    reject_bad_money_fields({})


def test_money_check_on_model_extra():
    from pydantic import BaseModel, ConfigDict

    class B(BaseModel):
        model_config = ConfigDict(extra="allow")
        customer_id: object = None

    with pytest.raises(HTTPException):
        reject_bad_money_fields(B(customer_id="c", amount_paisa=1.0))
    reject_bad_money_fields(B(customer_id="c", amount_paisa=5))


def test_draft_defaults_and_trim():
    v = validate_draft_body({"customer_id": "c1", "shop_name": "  Store  "})
    assert (v.customer_id, v.shop_name, v.include_proof_note) == ("c1", "Store", True)
    v = validate_draft_body({"customer_id": "c1", "shop_name": "x" * 100, "include_proof_note": False})
    assert len(v.shop_name) == 100 and v.include_proof_note is False
    assert validate_draft_body({"customer_id": "c1"}).shop_name is None


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"customer_id": None},
        {"customer_id": 5},
        {"customer_id": "c", "shop_name": ""},
        {"customer_id": "c", "shop_name": "   "},
        {"customer_id": "c", "shop_name": "x" * 101},
        {"customer_id": "c", "shop_name": 7},
        {"customer_id": "c", "include_proof_note": "yes"},
        {"customer_id": "c", "include_proof_note": 1},
    ],
)
def test_draft_invalid_request(body):
    with pytest.raises(HTTPException) as e:
        validate_draft_body(body)
    assert code(e) == "INVALID_REQUEST"


def test_language():
    assert validate_language("urdu") == "urdu"
    assert validate_language("roman_urdu") == "roman_urdu"
    for bad in (None, "english", "URDU", 3):
        with pytest.raises(HTTPException) as e:
            validate_language(bad)
        assert code(e) == "INVALID_LANGUAGE"


def test_message_text_limits_and_exactness():
    assert validate_message_text("a" * 1000) == "a" * 1000
    assert validate_message_text("  hi \n") == "  hi \n"
    for bad in ("", "  \n\t", "a" * 1001, None, 5, "bad\ud800"):
        with pytest.raises(HTTPException) as e:
            validate_message_text(bad)
        assert code(e) == "MESSAGE_TEXT_INVALID"


def test_status_filter():
    assert validate_status_filter(None) is None
    assert validate_status_filter("draft") == "draft"
    with pytest.raises(HTTPException) as e:
        validate_status_filter("sent")
    assert code(e) == "INVALID_STATUS"
