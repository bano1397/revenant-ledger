"""API tests for /customers/{id}/reminder-settings."""
from __future__ import annotations

from sqlalchemy import select

from app.models import AuditRecord, Customer, Reminder, ReminderSettings


def _customer(db, name="Ahmed", deleted=False):
    c = Customer(name=name, deleted=deleted)
    db.add(c)
    db.commit()
    return c


def _url(cid):
    return f"/customers/{cid}/reminder-settings"


def _audits(db):
    return list(db.scalars(select(AuditRecord).where(
        AuditRecord.action_type == "reminder_settings.update")).all())


def test_defaults(app_client):
    c = _customer(app_client.db)
    r = app_client.get(_url(c.id))
    assert r.status_code == 200
    assert r.json() == {
        "customer_id": c.id, "do_not_remind": False, "phone": None, "has_phone": False,
    }


def test_put_then_get_normalises_phone_with_default_country_code(app_client):
    c = _customer(app_client.db)
    r = app_client.put(_url(c.id), json={"do_not_remind": False, "phone": "0300 1234567"})
    assert r.status_code == 200
    assert r.json()["phone"] == "923001234567"
    assert r.json()["has_phone"] is True
    assert app_client.get(_url(c.id)).json()["phone"] == "923001234567"
    assert len(_audits(app_client.db)) == 1


def test_router_uses_configured_country_code(app_client):
    from dataclasses import replace
    from app import dependencies as deps
    from app.main import app

    cfg = replace(app_client.settings, default_country_code="44")
    app.dependency_overrides[deps.get_settings] = lambda: cfg
    try:
        c = _customer(app_client.db)
        r = app_client.put(_url(c.id), json={"do_not_remind": False, "phone": "07911123456"})
    finally:
        app.dependency_overrides[deps.get_settings] = lambda: app_client.settings
    assert r.status_code == 200
    assert r.json()["phone"] == "447911123456"


def test_null_clears_and_absent_keeps(app_client):
    c = _customer(app_client.db)
    app_client.put(_url(c.id), json={"do_not_remind": False, "phone": "923001234567"})
    kept = app_client.put(_url(c.id), json={"do_not_remind": True})
    assert kept.json()["phone"] == "923001234567"
    cleared = app_client.put(_url(c.id), json={"do_not_remind": True, "phone": None})
    assert cleared.json()["phone"] is None
    assert cleared.json()["has_phone"] is False


def test_invalid_phone_422_and_nothing_changes(app_client):
    c = _customer(app_client.db)
    for bad in ("abc", "123", "+92 300 12+34567", 12345678901, True):
        r = app_client.put(_url(c.id), json={"do_not_remind": True, "phone": bad})
        assert r.status_code == 422
        assert r.json()["error_code"] == "INVALID_PHONE"
        assert r.json()["message_ur"]
    assert app_client.db.get(ReminderSettings, c.id) is None
    assert _audits(app_client.db) == []


def test_non_boolean_or_missing_flag_422(app_client):
    c = _customer(app_client.db)
    for body in ({}, {"do_not_remind": "yes"}, {"do_not_remind": 1}, {"do_not_remind": None},
                 {"phone": "923001234567"}):
        r = app_client.put(_url(c.id), json=body)
        assert r.status_code == 422
        assert r.json()["error_code"] == "VALIDATION_ERROR"
    assert app_client.db.get(ReminderSettings, c.id) is None
    assert _audits(app_client.db) == []


def test_unknown_and_deleted_customer_404(app_client):
    gone = _customer(app_client.db, deleted=True)
    for cid in ("nope", gone.id):
        for r in (
            app_client.get(_url(cid)),
            app_client.put(_url(cid), json={"do_not_remind": True}),
        ):
            assert r.status_code == 404
            assert r.json()["error_code"] == "CUSTOMER_NOT_FOUND"
            assert r.json()["message_ur"]
    assert app_client.db.get(ReminderSettings, gone.id) is None


def test_noop_put_writes_no_audit(app_client):
    c = _customer(app_client.db)
    first = app_client.put(_url(c.id), json={"do_not_remind": True, "phone": "923001234567"})
    again = app_client.put(_url(c.id), json={"do_not_remind": True, "phone": "0300-1234567"})
    assert first.status_code == again.status_code == 200
    assert len(_audits(app_client.db)) == 1
    # Default state also writes nothing.
    d = _customer(app_client.db, name="Bilal")
    assert app_client.put(_url(d.id), json={"do_not_remind": False}).status_code == 200
    assert len(_audits(app_client.db)) == 1
