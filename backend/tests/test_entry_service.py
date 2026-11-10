"""Tests for services/entry_service.py: no commits, rollback safety, audit types."""
import pytest
from fastapi import HTTPException

from app.models.audit import AuditRecord
from app.models.customer import Customer
from app.models.entry import Entry
from app.services.audit_writer import write_audit
from app.services.customer_service import create_customer_record
from app.services.entry_service import confirm_entry_record, create_entry_record


def _make_customer(db) -> Customer:
    customer = create_customer_record(db, "Ali", "shopkeeper")
    db.commit()
    return customer


def _create(db, customer, *, source="page:p1:row1", status="proposed", amount=1000):
    return create_entry_record(
        db,
        customer=customer,
        amount_paisa=amount,
        entry_type="udhaar",
        entry_date="2024-11-05",
        source=source,
        notes=None,
        confidence_amount="high",
        confidence_type="high",
        confidence_date="high",
        initial_status=status,
    )


def test_create_entry_record_does_not_commit(db):
    customer = _make_customer(db)
    audit_before = db.query(AuditRecord).count()
    entry = _create(db, customer)
    assert entry.id is not None
    db.rollback()
    assert db.query(Entry).count() == 0
    assert db.query(AuditRecord).filter(AuditRecord.record_type == "entry").count() == 0
    assert db.query(AuditRecord).count() == audit_before


def test_create_entry_audit_action_types(db):
    customer = _make_customer(db)
    proposed = _create(db, customer, source="page:p1:row1")
    manual = _create(db, customer, source="manual", status="confirmed", amount=2000)
    actions = {
        r.record_id: (r.action_type, r.record_type, r.actor)
        for r in db.query(AuditRecord).filter(AuditRecord.record_type == "entry")
    }
    assert actions[proposed.id] == ("entry.create", "entry", "shopkeeper")
    assert actions[manual.id] == ("entry.create_confirmed", "entry", "shopkeeper")


def test_confirm_entry_record_does_not_commit(db):
    customer = _make_customer(db)
    entry = _create(db, customer)
    db.commit()
    confirm_entry_record(db, entry)
    assert entry.status == "confirmed"
    db.rollback()
    db.refresh(entry)
    assert entry.status == "proposed"
    assert (
        db.query(AuditRecord).filter(AuditRecord.action_type == "entry.confirm").count()
        == 0
    )


def test_confirm_writes_entry_confirm_audit(db):
    customer = _make_customer(db)
    entry = _create(db, customer)
    confirm_entry_record(db, entry)
    record = (
        db.query(AuditRecord).filter(AuditRecord.action_type == "entry.confirm").one()
    )
    assert record.record_id == entry.id
    assert record.record_type == "entry"
    assert record.actor == "shopkeeper"


def test_duplicate_entry_leaves_session_usable_after_rollback(db):
    customer = _make_customer(db)
    first = _create(db, customer)
    confirm_entry_record(db, first)
    db.commit()
    second = _create(db, customer)
    db.commit()
    with pytest.raises(HTTPException) as exc:
        confirm_entry_record(db, second)
    assert exc.value.status_code == 409
    assert exc.value.detail["error_code"] == "DUPLICATE_ENTRY"
    db.rollback()
    # Session still works and the second entry is still proposed.
    db.refresh(second)
    assert second.status == "proposed"
    assert db.query(Entry).count() == 2
    third = _create(db, customer, amount=3000)
    assert third.id is not None


def test_already_confirmed_raises(db):
    customer = _make_customer(db)
    entry = _create(db, customer)
    confirm_entry_record(db, entry)
    with pytest.raises(HTTPException) as exc:
        confirm_entry_record(db, entry)
    assert exc.value.detail["error_code"] == "ALREADY_CONFIRMED"


@pytest.mark.parametrize(
    "action_type,record_type,actor",
    [
        ("page.upload", "page", "shopkeeper"),
        ("page.create", "page", "system"),
        ("page.read_failed", "page", "system"),
        ("page_row.create", "page_row", "system"),
        ("page_row.update", "page_row", "shopkeeper"),
        ("page_row.confirm", "page_row", "shopkeeper"),
        ("page_row.reject", "page_row", "shopkeeper"),
        ("page_row.restore", "page_row", "shopkeeper"),
        ("page_row.link_customer", "page_row", "shopkeeper"),
        ("import.create", "import", "shopkeeper"),
    ],
)
def test_write_audit_accepts_page_review_types(db, action_type, record_type, actor):
    record = write_audit(db, action_type, "rec-1", record_type, actor, None, {"k": 1})
    db.commit()
    stored = db.query(AuditRecord).filter(AuditRecord.id == record.id).one()
    assert stored.action_type == action_type
    assert stored.record_type == record_type
    assert stored.actor == actor
