"""Tests for the Reminder and ReminderSettings ORM models."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import BigInteger, Float, create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.database import Base
from app.models import Customer, Entry, Reminder, ReminderSettings


@pytest.fixture()
def session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    try:
        yield s
    finally:
        s.close()
        engine.dispose()


@pytest.fixture()
def seeded(session: Session):
    c = Customer(name="Ahmed")
    session.add(c)
    session.flush()
    e = Entry(
        customer_id=c.id,
        amount_paisa=125000,
        entry_type="udhaar",
        entry_date="2026-10-03",
        source="manual",
        status="confirmed",
    )
    session.add(e)
    session.commit()
    return c, e


def _reminder(c, e, **over) -> Reminder:
    data = dict(
        customer_id=c.id,
        language="urdu",
        message_text="hello",
        balance_paisa=125000,
        oldest_unpaid_date="2026-10-03",
        days_overdue=5,
        oldest_unpaid_entry_id=e.id,
        proof_source="manual",
    )
    data.update(over)
    return Reminder(**data)


def _add_fails(session: Session, obj) -> None:
    session.add(obj)
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_reminder_defaults(session, seeded):
    c, e = seeded
    r = _reminder(c, e)
    session.add(r)
    session.commit()
    assert r.id
    assert r.status == "draft"
    assert r.include_proof_note is True
    assert r.proof_available is False
    assert r.share_link is None and r.approved_at is None
    assert r.created_at is not None and r.updated_at is not None


def test_settings_defaults(session, seeded):
    c, _ = seeded
    s = ReminderSettings(customer_id=c.id)
    session.add(s)
    session.commit()
    assert s.do_not_remind is False
    assert s.phone is None


def test_valid_approved_and_proof_rows(session, seeded):
    c, e = seeded
    r = _reminder(
        c,
        e,
        status="approved",
        share_link="https://wa.me/?text=x",
        approved_at=datetime.now(timezone.utc),
        proof_available=True,
        proof_filename="reminder-ahmed-proof.png",
    )
    session.add(r)
    session.commit()


@pytest.mark.parametrize(
    "over",
    [
        # link and approval time on a draft
        {"share_link": "https://wa.me/?text=x",
         "approved_at": datetime(2026, 1, 1, tzinfo=timezone.utc)},
        {"status": "approved"},  # approved without link
        {"status": "approved", "share_link": "https://wa.me/?text=x"},  # no approved_at
        {"proof_filename": "reminder-a-proof.png"},  # filename without flag
        {"proof_available": True},  # flag without filename
        {"balance_paisa": 0},
        {"balance_paisa": -5},
        {"days_overdue": -1},
        {"status": "sent"},
        {"language": "english"},
    ],
)
def test_reminder_checks_reject_violations(session, seeded, over):
    c, e = seeded
    _add_fails(session, _reminder(c, e, **over))


@pytest.mark.parametrize("phone", ["1234567", "1" * 16, "0923001234567", ""])
def test_settings_phone_check_rejects(session, seeded, phone):
    c, _ = seeded
    _add_fails(session, ReminderSettings(customer_id=c.id, phone=phone))


def test_settings_phone_check_accepts_valid(session, seeded):
    c, _ = seeded
    session.add(ReminderSettings(customer_id=c.id, phone="923001234567"))
    session.commit()


def test_only_one_open_draft_per_customer(session, seeded):
    c, e = seeded
    session.add(_reminder(c, e))
    session.commit()
    _add_fails(session, _reminder(c, e))


def test_multiple_approved_and_discarded_allowed(session, seeded):
    c, e = seeded
    now = datetime.now(timezone.utc)
    for _ in range(2):
        session.add(
            _reminder(
                c, e, status="approved", share_link="https://wa.me/?text=x",
                approved_at=now,
            )
        )
        session.add(_reminder(c, e, status="discarded"))
    session.commit()
    # a new draft is still allowed alongside them
    session.add(_reminder(c, e))
    session.commit()


def test_no_phone_or_float_columns():
    cols = Reminder.__table__.columns
    assert "phone" not in cols
    for col in cols:
        assert not isinstance(col.type, Float)
    assert isinstance(cols["balance_paisa"].type, BigInteger)
    assert isinstance(Reminder.__table__.columns["balance_paisa"].type, BigInteger)
