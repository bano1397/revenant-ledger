"""Tests for services/customer_service.py: no commits, audit records, alias rules."""
import json

import pytest
from fastapi import HTTPException

from app.models.audit import AuditRecord
from app.models.customer import Customer, CustomerAlias
from app.services.customer_service import create_alias_record, create_customer_record


def test_create_customer_record_does_not_commit(db):
    customer = create_customer_record(db, "Ali", "shopkeeper")
    assert customer.id is not None
    db.rollback()
    assert db.query(Customer).count() == 0
    assert db.query(AuditRecord).count() == 0


def test_create_customer_writes_customer_create_audit(db):
    customer = create_customer_record(db, "Ali", "shopkeeper")
    record = db.query(AuditRecord).one()
    assert record.action_type == "customer.create"
    assert record.record_type == "customer"
    assert record.record_id == customer.id
    assert record.actor == "shopkeeper"
    assert record.snapshot_before is None
    assert json.loads(record.snapshot_after)["name"] == "Ali"


def test_create_alias_record_does_not_commit(db):
    customer = create_customer_record(db, "Ali", "shopkeeper")
    db.commit()
    alias = create_alias_record(db, customer, "علی")
    assert alias.id is not None
    db.rollback()
    assert db.query(CustomerAlias).count() == 0
    assert db.query(AuditRecord).filter(AuditRecord.record_type == "alias").count() == 0
    assert db.query(Customer).count() == 1


def test_create_alias_writes_alias_create_audit(db):
    customer = create_customer_record(db, "Ali", "shopkeeper")
    alias = create_alias_record(db, customer, "Aali")
    record = db.query(AuditRecord).filter(AuditRecord.record_type == "alias").one()
    assert record.action_type == "alias.create"
    assert record.record_id == alias.id
    assert record.actor == "shopkeeper"


def test_duplicate_alias_raises_and_session_stays_usable(db):
    customer = create_customer_record(db, "Ali", "shopkeeper")
    create_alias_record(db, customer, "Aali")
    db.commit()
    with pytest.raises(HTTPException) as exc:
        create_alias_record(db, customer, "Aali")
    assert exc.value.status_code == 409
    assert exc.value.detail["error_code"] == "ALIAS_ALREADY_EXISTS"
    db.rollback()
    assert db.query(CustomerAlias).count() == 1
    assert create_customer_record(db, "Bilal", "system").id is not None
