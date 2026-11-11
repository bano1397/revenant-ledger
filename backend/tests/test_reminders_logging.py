"""Log hygiene for reminders-and-voice (Req 7.7, 9.19, 10.8).

Runs the settings, draft, edit, approve, discard and query flows, including a forced
database error and a failing extractor, with distinctive values, and checks that no
log record (message, arguments or traceback) contains any of them.
"""
from __future__ import annotations

import logging

from sqlalchemy.exc import SQLAlchemyError

from app.models import Customer, Entry
from app.reminders import reminder_service, settings_service
from tests.helpers.extractors import FakeExtractor, FakeExtractorProvider

NAME = "Zubaida Quraishi"
NAME2 = "Kamran Dostzada"
PHONE_RAW = "0300 7654321"
PHONE = "923007654321"
EDITED = "EDITED-MARKER-Qx7 shukriya"
SQL_SECRET = "bound-param-Zubaida-923007654321"
TRANSCRIPT = "Zubaida Quraishi ka kitna baqi hai?"
AMOUNT_PAISA = 1234567  # Rs. 12,345.67

FORBIDDEN = (
    NAME, NAME2, "Zubaida", "Quraishi", "Dostzada", PHONE, "7654321", EDITED,
    SQL_SECRET, TRANSCRIPT, "12,345", "12345.67", str(AMOUNT_PAISA),
)


def _owing(db, name: str) -> Customer:
    c = Customer(name=name)
    db.add(c)
    db.flush()
    db.add(
        Entry(
            customer_id=c.id, amount_paisa=AMOUNT_PAISA, entry_type="udhaar",
            entry_date="2026-05-01", source="manual", status="confirmed",
        )
    )
    db.commit()
    return c


def _assert_clean(caplog) -> None:
    # caplog.text holds the formatted records, including any traceback text.
    haystacks = [caplog.text] + [r.getMessage() for r in caplog.records]
    for record in caplog.records:
        haystacks.append(repr(record.args))
    for text in haystacks:
        for secret in FORBIDDEN:
            assert secret not in text, f"log leaked {secret!r}"


def test_no_customer_values_in_logs(reminder_client, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    db = reminder_client.db
    c = _owing(db, NAME)
    c2 = _owing(db, NAME2)

    # settings
    r = reminder_client.put(
        f"/customers/{c.id}/reminder-settings",
        json={"do_not_remind": False, "phone": PHONE_RAW},
    )
    assert r.status_code == 200
    bad = reminder_client.put(
        f"/customers/{c.id}/reminder-settings",
        json={"do_not_remind": False, "phone": "not a phone " + NAME},
    )
    assert bad.status_code == 422

    # draft, edit, approve
    d = reminder_client.post(
        "/reminders/drafts", json={"customer_id": c.id, "language": "roman_urdu"}
    )
    assert d.status_code == 201
    rid = d.json()["reminder_id"]
    assert reminder_client.patch(
        f"/reminders/{rid}", json={"message_text": EDITED}
    ).status_code == 200
    a = reminder_client.post(f"/reminders/{rid}/approve")
    assert a.status_code == 200 and PHONE in a.json()["share_link"]

    # draft and discard for a second customer
    d2 = reminder_client.post(
        "/reminders/drafts", json={"customer_id": c2.id, "language": "urdu"}
    )
    assert d2.status_code == 201
    assert reminder_client.post(
        f"/reminders/{d2.json()['reminder_id']}/discard"
    ).status_code == 200
    assert reminder_client.get("/reminders/candidates").status_code == 200

    # forced database errors in the reminder and settings write paths
    def boom(*args, **kwargs):
        raise SQLAlchemyError(SQL_SECRET)

    with monkeypatch.context() as m:
        m.setattr(reminder_service, "write_audit", boom)
        failed = reminder_client.post(
            "/reminders/drafts", json={"customer_id": c2.id, "language": "roman_urdu"}
        )
        assert failed.status_code == 500
        assert failed.json()["error_code"] == "INTERNAL_ERROR"
        assert SQL_SECRET not in failed.text
    with monkeypatch.context() as m:
        m.setattr(settings_service, "write_audit", boom)
        failed = reminder_client.put(
            f"/customers/{c2.id}/reminder-settings",
            json={"do_not_remind": True, "phone": PHONE_RAW},
        )
        assert failed.status_code == 500
        assert SQL_SECRET not in failed.text

    # queries: fallback, then a failing extractor
    q = reminder_client.post("/queries", json={"text": TRANSCRIPT})
    assert q.status_code == 200
    fake = FakeExtractor(RuntimeError(f"gemini failed for {TRANSCRIPT} {SQL_SECRET}"))
    reminder_client.provider.extractor_provider = FakeExtractorProvider(fake)
    q = reminder_client.post("/queries", json={"text": TRANSCRIPT})
    assert q.status_code == 200 and q.json()["parser_used"] == "fallback"
    assert fake.calls == 1
    bad_q = reminder_client.post("/queries", json={"text": "   "})
    assert bad_q.status_code == 422

    _assert_clean(caplog)
