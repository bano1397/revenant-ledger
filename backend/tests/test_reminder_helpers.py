"""Tests for the DB-backed reminder test helpers (task 5.1)."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from hypothesis import given
from sqlalchemy import select

from app import dependencies as deps
from app.models.customer import Customer
from app.models.entry import Entry
from app.models.reminder_settings import ReminderSettings
from app.services.balance import compute_balance_and_overdue
from tests.helpers.ledger import (
    CustomerSpec,
    EntrySpec,
    LedgerSpec,
    build_ledger,
    independent_balance,
)
from tests.helpers.env import make_env
from tests.helpers.pages import make_page_with_row
from tests.strategies_reminders import ledger_specs

TODAY = date(2026, 6, 15)


def _spec() -> LedgerSpec:
    return LedgerSpec(
        customers=(
            CustomerSpec("Ahmed", aliases=("Ahmad",), phone="923001234567"),
            CustomerSpec("Bilal", do_not_remind=True),
            CustomerSpec("Gone", deleted=True),
        ),
        entries=(
            EntrySpec(0, 1000, "udhaar", "2026-01-01"),
            EntrySpec(0, 400, "jama", "2026-02-01"),
            EntrySpec(0, 999, "udhaar", "2026-03-01", status="proposed"),
            EntrySpec(0, 777, "udhaar", "2026-03-02", deleted=True),
            EntrySpec(1, 500, "jama", "2026-01-05"),
            EntrySpec(9, 1, "udhaar", "2026-01-05"),  # out of range: skipped
        ),
    )


def test_build_ledger_inserts_rows(db):
    ids = build_ledger(db, _spec())
    assert len(ids) == 3
    assert db.scalar(select(Customer).where(Customer.id == ids[2])).deleted is True
    assert [a.alias for a in db.get(Customer, ids[0]).aliases] == ["Ahmad"]
    assert db.get(ReminderSettings, ids[0]).phone == "923001234567"
    assert db.get(ReminderSettings, ids[1]).do_not_remind is True
    assert db.get(ReminderSettings, ids[2]) is None
    assert db.query(Entry).count() == 5


def test_independent_balance_matches_ledger(db):
    ids = build_ledger(db, _spec())
    for i, cid in enumerate(ids[:2]):
        entries = db.query(Entry).filter(Entry.customer_id == cid).all()
        expected = compute_balance_and_overdue(cid, db, TODAY).balance_paisa
        assert independent_balance(entries) == expected
    assert independent_balance(db.query(Entry).filter(Entry.customer_id == ids[0]).all()) == 600


def test_independent_balance_on_specs():
    spec = _spec()
    assert independent_balance(e for e in spec.entries if e.customer_index == 0) == 600


@pytest.mark.parametrize("fmt", ["png", "jpeg", "webp"])
def test_make_page_with_row_formats(db, image_store, app_settings, fmt):
    made = make_page_with_row(db, image_store, fmt)
    assert made.source == f"page:{made.page_id}:row1"
    assert image_store.exists(made.image_key)
    data = image_store.load(made.image_key)
    assert len(data) > 0
    # Images live under the per-test temporary directory only.
    stored = list(Path(app_settings.page_image_dir).rglob(made.image_key))
    assert len(stored) == 1


def test_make_page_without_image(db, image_store):
    made = make_page_with_row(db, image_store, "png", store_image=False)
    assert not image_store.exists(made.image_key)


def test_reminder_client_uses_fixed_date_and_provider(reminder_client):
    assert reminder_client.get("/customers").status_code == 200
    from app.main import app

    assert app.dependency_overrides[deps.get_today]() == reminder_client.today
    provider = app.dependency_overrides[deps.get_extractor_provider]()
    assert provider() is None
    sentinel = object()
    reminder_client.provider.extractor_provider = lambda: sentinel
    assert provider() is sentinel


def test_reminder_client_overrides_removed_after_use():
    from app.main import app

    assert deps.get_today not in app.dependency_overrides


@given(spec=ledger_specs())
def test_ledger_spec_strategy_builds_and_oracle_agrees(spec):
    assert len(spec.customers) <= 20 and len(spec.entries) <= 50
    with make_env() as env:
        ids = build_ledger(env.session, spec)
        assert len(ids) == len(spec.customers)
        for cid in ids:
            entries = env.session.query(Entry).filter(Entry.customer_id == cid).all()
            record = compute_balance_and_overdue(cid, env.session, TODAY)
            assert record.balance_paisa == independent_balance(entries)
