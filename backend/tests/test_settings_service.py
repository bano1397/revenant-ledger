"""Tests for reminders.settings_service."""
from __future__ import annotations

import json

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.models import AuditRecord, Customer, Entry, Reminder, ReminderSettings
from app.reminders import settings_service as svc
from app.schemas.reminder import ReminderSettingsBody


def _code(exc: HTTPException) -> str:
    return exc.detail["error_code"]


def _customer(db, name="Ahmed", deleted=False):
    c = Customer(name=name, deleted=deleted)
    db.add(c)
    db.flush()
    e = Entry(
        customer_id=c.id, amount_paisa=1000, entry_type="udhaar",
        entry_date="2026-09-01", source="manual", status="confirmed",
    )
    db.add(e)
    db.flush()
    db.commit()
    return c, e


def _draft(db, c, e):
    r = Reminder(
        customer_id=c.id, language="urdu", message_text="hi", balance_paisa=1000,
        oldest_unpaid_date="2026-09-01", days_overdue=3,
        oldest_unpaid_entry_id=e.id, proof_source="manual", status="draft",
    )
    db.add(r)
    db.commit()
    return r


def _body(**kw):
    return ReminderSettingsBody(**kw)


def _audits(db, action=None):
    q = select(AuditRecord)
    if action:
        q = q.where(AuditRecord.action_type == action)
    return list(db.scalars(q).all())


def test_defaults_without_row(db):
    c, _ = _customer(db)
    v = svc.get_settings_view(db, c.id)
    assert (v.do_not_remind, v.phone, v.has_phone) == (False, None, False)


def test_unknown_and_deleted_customer_404(db):
    d, _ = _customer(db, "Gone", deleted=True)
    for cid in ("nope", d.id):
        with pytest.raises(HTTPException) as ei:
            svc.get_settings_view(db, cid)
        assert ei.value.status_code == 404 and _code(ei.value) == "CUSTOMER_NOT_FOUND"
        with pytest.raises(HTTPException) as ei:
            svc.update_settings(db, cid, _body(do_not_remind=False))
        assert _code(ei.value) == "CUSTOMER_NOT_FOUND"
    assert db.scalars(select(ReminderSettings)).all() == []


def test_store_normalised_phone_and_clear(db):
    c, _ = _customer(db)
    v = svc.update_settings(db, c.id, _body(do_not_remind=False, phone="0300 1234567"))
    assert v.phone == "923001234567" and v.has_phone
    assert svc.get_settings_view(db, c.id).phone == "923001234567"
    v = svc.update_settings(db, c.id, _body(do_not_remind=False, phone=None))
    assert v.phone is None and not v.has_phone
    assert len(_audits(db, "reminder_settings.update")) == 2


def test_custom_country_code(db):
    c, _ = _customer(db)
    v = svc.update_settings(db, c.id, _body(do_not_remind=False, phone="0712345678"), "44")
    assert v.phone == "44712345678"


def test_absent_phone_keeps_stored(db):
    c, _ = _customer(db)
    svc.update_settings(db, c.id, _body(do_not_remind=False, phone="923001234567"))
    v = svc.update_settings(db, c.id, _body(do_not_remind=True))
    assert v.phone == "923001234567" and v.do_not_remind


@pytest.mark.parametrize("bad", ["abc", "", "123", 12345678, True, ["1"]])
def test_invalid_phone_changes_nothing(db, bad):
    c, e = _customer(db)
    r = _draft(db, c, e)
    with pytest.raises(HTTPException) as ei:
        svc.update_settings(db, c.id, _body(do_not_remind=True, phone=bad))
    assert ei.value.status_code == 422 and _code(ei.value) == "INVALID_PHONE"
    assert db.scalars(select(ReminderSettings)).all() == []
    db.refresh(r)
    assert r.status == "draft"
    assert _audits(db) == []


@pytest.mark.parametrize("kwargs", [{}, {"do_not_remind": "yes"}, {"do_not_remind": 1}, {"do_not_remind": None}])
def test_non_boolean_flag_changes_nothing(db, kwargs):
    c, _ = _customer(db)
    with pytest.raises(HTTPException) as ei:
        svc.update_settings(db, c.id, _body(phone="923001234567", **kwargs))
    assert ei.value.status_code == 422 and _code(ei.value) == "VALIDATION_ERROR"
    assert db.scalars(select(ReminderSettings)).all() == []
    assert _audits(db) == []


def test_noop_update_writes_nothing(db):
    c, _ = _customer(db)
    svc.update_settings(db, c.id, _body(do_not_remind=False, phone="923001234567"))
    n = len(_audits(db))
    svc.update_settings(db, c.id, _body(do_not_remind=False, phone="0300-1234567"))
    assert len(_audits(db)) == n
    # default state, no row: a no-op creates no row and no audit
    c2, _ = _customer(db, "B")
    svc.update_settings(db, c2.id, _body(do_not_remind=False))
    assert len(_audits(db)) == n
    assert db.get(ReminderSettings, c2.id) is None


def test_one_audit_per_change_with_snapshots(db):
    c, _ = _customer(db)
    svc.update_settings(db, c.id, _body(do_not_remind=True, phone="923001234567"))
    (a,) = _audits(db, "reminder_settings.update")
    assert (a.record_type, a.actor, a.record_id) == ("reminder_settings", "shopkeeper", c.id)
    assert json.loads(a.snapshot_before) == {
        "customer_id": c.id, "do_not_remind": False, "phone": None}
    assert json.loads(a.snapshot_after) == {
        "customer_id": c.id, "do_not_remind": True, "phone": "923001234567"}


def test_do_not_remind_discards_open_drafts_with_system_audit(db):
    c, e = _customer(db)
    r = _draft(db, c, e)
    svc.update_settings(db, c.id, _body(do_not_remind=True))
    db.refresh(r)
    assert r.status == "discarded" and r.share_link is None
    (d,) = _audits(db, "reminder.discard")
    assert (d.actor, d.record_type, d.record_id) == ("system", "reminder", r.id)
    assert len(_audits(db, "reminder_settings.update")) == 1


def test_turning_flag_off_does_not_touch_reminders(db):
    c, e = _customer(db)
    svc.update_settings(db, c.id, _body(do_not_remind=True))
    r = _draft(db, c, e)
    svc.update_settings(db, c.id, _body(do_not_remind=False))
    db.refresh(r)
    assert r.status == "draft"
    assert _audits(db, "reminder.discard") == []


def test_rollback_when_audit_fails(db, monkeypatch):
    c, e = _customer(db)
    r = _draft(db, c, e)

    def boom(*a, **k):
        raise SQLAlchemyError("secret param Ahmed 923001234567")

    monkeypatch.setattr(svc, "write_audit", boom)
    with pytest.raises(HTTPException) as ei:
        svc.update_settings(db, c.id, _body(do_not_remind=True, phone="923001234567"))
    assert ei.value.status_code == 500
    assert _code(ei.value) == "INTERNAL_ERROR"
    assert "not saved" in ei.value.detail["message"]
    assert "Ahmed" not in json.dumps(ei.value.detail, ensure_ascii=False)
    assert db.scalars(select(ReminderSettings)).all() == []
    db.refresh(r)
    assert r.status == "draft"
    assert _audits(db) == []


def test_carry_do_not_remind(db):
    src, _ = _customer(db, "Src")
    tgt, e = _customer(db, "Tgt")
    r = _draft(db, tgt, e)
    svc.update_settings(db, src.id, _body(do_not_remind=True))
    svc.update_settings(db, tgt.id, _body(do_not_remind=False, phone="923001234567"))
    svc.carry_do_not_remind(db, src.id, tgt.id)
    db.commit()
    v = svc.get_settings_view(db, tgt.id)
    assert v.do_not_remind and v.phone == "923001234567"
    db.refresh(r)
    assert r.status == "discarded"
    (d,) = _audits(db, "reminder.discard")
    assert d.actor == "system"
    upd = [a for a in _audits(db, "reminder_settings.update") if a.record_id == tgt.id]
    assert upd[-1].actor == "system"


def test_carry_creates_row_for_target_without_settings(db):
    src, _ = _customer(db, "Src")
    tgt, _ = _customer(db, "Tgt")
    svc.update_settings(db, src.id, _body(do_not_remind=True))
    svc.carry_do_not_remind(db, src.id, tgt.id)
    db.commit()
    assert svc.get_settings_view(db, tgt.id).do_not_remind is True


def test_carry_noop_when_source_not_flagged_or_target_already(db):
    src, _ = _customer(db, "Src")
    tgt, _ = _customer(db, "Tgt")
    svc.carry_do_not_remind(db, src.id, tgt.id)  # no source row
    svc.update_settings(db, src.id, _body(do_not_remind=False))
    svc.carry_do_not_remind(db, src.id, tgt.id)  # source false
    assert db.get(ReminderSettings, tgt.id) is None
    svc.update_settings(db, src.id, _body(do_not_remind=True))
    svc.update_settings(db, tgt.id, _body(do_not_remind=True))
    n = len(_audits(db))
    svc.carry_do_not_remind(db, src.id, tgt.id)  # target already flagged
    assert len(_audits(db)) == n


def test_settings_survive_soft_delete(db):
    c, _ = _customer(db)
    svc.update_settings(db, c.id, _body(do_not_remind=True))
    c.deleted = True
    db.commit()
    assert db.get(ReminderSettings, c.id).do_not_remind is True
