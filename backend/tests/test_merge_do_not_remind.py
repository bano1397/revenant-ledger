"""Merge hook: Do_Not_Remind carries to the merge target (Req 1.12, 1.13)."""
import json

import pytest

from app.models.audit import AuditRecord
from app.models.customer import Customer
from app.models.entry import Entry
from app.models.reminder import Reminder
from app.models.reminder_settings import ReminderSettings


def _create(client, name: str) -> str:
    r = client.post("/customers", json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _merge(client, source_id: str, target_id: str):
    return client.post(
        f"/customers/{source_id}/merge",
        json={"source_customer_id": source_id, "target_customer_id": target_id},
    )


def _set_settings(db, customer_id: str, dnr: bool, phone: str | None = None) -> None:
    db.add(ReminderSettings(customer_id=customer_id, do_not_remind=dnr, phone=phone))
    db.commit()


def _add_draft(db, customer_id: str) -> str:
    entry = Entry(
        customer_id=customer_id, entry_type="udhaar", amount_paisa=5000,
        entry_date="2025-11-01", status="confirmed", source="manual",
    )
    db.add(entry)
    db.commit()
    rem = Reminder(
        customer_id=customer_id, status="draft", language="urdu",
        message_text="x", balance_paisa=5000, oldest_unpaid_date="2025-11-01",
        days_overdue=3, oldest_unpaid_entry_id=entry.id, proof_source="manual",
        proof_available=False,
    )
    db.add(rem)
    db.commit()
    return rem.id


def _dnr(db, customer_id: str) -> bool | None:
    db.expire_all()
    row = db.get(ReminderSettings, customer_id)
    return None if row is None else bool(row.do_not_remind)


def _audits(db, record_id: str, action_type: str) -> list[AuditRecord]:
    db.expire_all()
    return (
        db.query(AuditRecord)
        .filter(AuditRecord.record_id == record_id, AuditRecord.action_type == action_type)
        .all()
    )


def test_flagged_source_flags_target_and_discards_its_drafts(client, db):
    source = _create(client, "Ali")
    target = _create(client, "Ali Khan")
    _set_settings(db, source, True)
    draft_id = _add_draft(db, target)

    r = _merge(client, source, target)

    assert r.status_code == 200, r.text
    assert set(r.json()) >= {"id", "name", "deleted"}  # response shape unchanged
    assert _dnr(db, target) is True
    db.expire_all()
    assert db.get(Reminder, draft_id).status == "discarded"
    discards = _audits(db, draft_id, "reminder.discard")
    assert len(discards) == 1 and discards[0].actor == "system"
    updates = _audits(db, target, "reminder_settings.update")
    assert len(updates) == 1 and updates[0].actor == "system"


def test_unflagged_source_changes_nothing(client, db):
    source = _create(client, "Ali")
    target = _create(client, "Ali Khan")
    draft_id = _add_draft(db, target)

    assert _merge(client, source, target).status_code == 200

    assert _dnr(db, target) is None
    db.expire_all()
    assert db.get(Reminder, draft_id).status == "draft"
    assert _audits(db, target, "reminder_settings.update") == []


def test_explicit_false_source_changes_nothing(client, db):
    source = _create(client, "Ali")
    target = _create(client, "Ali Khan")
    _set_settings(db, source, False)

    assert _merge(client, source, target).status_code == 200
    assert _dnr(db, target) is None


def test_already_flagged_target_stays_flagged_without_new_audit(client, db):
    source = _create(client, "Ali")
    target = _create(client, "Ali Khan")
    _set_settings(db, source, True)
    _set_settings(db, target, True, "923001234567")

    assert _merge(client, source, target).status_code == 200

    assert _dnr(db, target) is True
    assert db.get(ReminderSettings, target).phone == "923001234567"
    assert _audits(db, target, "reminder_settings.update") == []


def test_flag_keeps_target_phone(client, db):
    source = _create(client, "Ali")
    target = _create(client, "Ali Khan")
    _set_settings(db, source, True)
    _set_settings(db, target, False, "923001234567")

    assert _merge(client, source, target).status_code == 200

    db.expire_all()
    row = db.get(ReminderSettings, target)
    assert row.do_not_remind is True and row.phone == "923001234567"


def test_hook_failure_rolls_the_whole_merge_back(client, db, monkeypatch):
    source = _create(client, "Ali")
    target = _create(client, "Ali Khan")
    _set_settings(db, source, True)
    draft_id = _add_draft(db, target)

    def boom(*args, **kwargs):
        raise RuntimeError("hook failed")

    monkeypatch.setattr("app.routers.customers.carry_do_not_remind", boom)
    try:
        r = _merge(client, source, target)
        failed = r.status_code >= 500
    except RuntimeError:
        failed = True
    assert failed
    db.rollback()  # what closing the request session does in production

    db.expire_all()
    assert db.get(Customer, source).deleted is False
    assert _dnr(db, target) is None
    assert db.get(Reminder, draft_id).status == "draft"
    assert _audits(db, target, "customer.merge_target") == []


def test_merge_target_audit_still_written(client, db):
    source = _create(client, "Ali")
    target = _create(client, "Ali Khan")
    _set_settings(db, source, True)

    assert _merge(client, source, target).status_code == 200
    recs = _audits(db, target, "customer.merge_target")
    assert len(recs) == 1
    assert json.loads(recs[0].snapshot_after)["merged_from"] == source
