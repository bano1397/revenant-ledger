from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.reminders.share import build_share_object
from app.schemas.reminder import (
    CandidateRead,
    DraftBody,
    EditBody,
    ReminderRead,
    ReminderSettingsBody,
    reminder_read,
)

NOW = datetime(2026, 10, 5, tzinfo=timezone.utc)


def make(**kw):
    base = dict(
        id="r1", customer_id="c1", status="draft", language="urdu",
        shop_name=None, include_proof_note=True, message_text="hello",
        balance_paisa=125000, oldest_unpaid_date="2026-10-03", days_overdue=2,
        proof_available=False, proof_filename=None, share_link=None,
        approved_at=None, created_at=NOW,
    )
    base.update(kw)
    return SimpleNamespace(**base)


def test_absent_null_present_distinguishable():
    assert "phone" not in ReminderSettingsBody(do_not_remind=True).model_fields_set
    assert "phone" in ReminderSettingsBody(phone=None).model_fields_set
    assert ReminderSettingsBody(phone="0300").phone == "0300"
    assert DraftBody().include_proof_note is True
    assert "message_text" not in EditBody().model_fields_set


def test_non_object_body_rejected():
    for model in (ReminderSettingsBody, DraftBody, EditBody):
        with pytest.raises(ValidationError):
            model.model_validate([1, 2])
        with pytest.raises(ValidationError):
            model.model_validate("text")


def test_lenient_models_keep_extra_keys():
    assert DraftBody(customer_id=1, balance_paisa=1.5).model_extra == {"balance_paisa": 1.5}


def test_direction_by_language():
    assert reminder_read(make(language="urdu"), "A").direction == "rtl"
    assert reminder_read(make(language="roman_urdu"), "A").direction == "ltr"


def test_delivery_only_when_approved():
    assert reminder_read(make(), "A").delivery is None
    assert reminder_read(make(status="discarded"), "A").delivery is None
    r = make(status="approved", share_link="https://wa.me/?text=x", approved_at=NOW)
    out = reminder_read(r, "A")
    assert out.delivery == "manual_share"
    assert out.approved_at == NOW


def test_share_matches_dataclass_and_top_level_link():
    r = make(
        status="approved", share_link="https://wa.me/1?text=hello",
        approved_at=NOW, proof_available=True, proof_filename="reminder-a-proof.png",
    )
    out = reminder_read(r, "A")
    assert out.share.model_dump() == build_share_object(r).as_dict()
    assert out.share_link == out.share.share_link == r.share_link
    assert out.proof_url == "/reminders/r1/proof"
    assert out.share.proof_content_type == "image/png"


def test_draft_has_no_link_and_no_proof_fields_without_crop():
    out = reminder_read(make(), "A")
    assert out.share_link is None and out.share.share_text is None
    assert out.proof_url is None and out.proof_filename is None


def test_money_fields_are_int():
    out = reminder_read(make(), "A")
    assert isinstance(out.balance_paisa, int)
    with pytest.raises(ValidationError):
        ReminderRead.model_validate({**out.model_dump(), "balance_paisa": "x"})
    c = CandidateRead(
        customer_id="c", customer_name="n", balance_paisa=5,
        oldest_unpaid_date="2026-01-01", days_overdue=0, has_phone=False,
        do_not_remind=False, proof_available=False, last_approved_at=None,
        open_draft_id=None,
    )
    assert isinstance(c.balance_paisa, int)
