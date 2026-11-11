"""Reminder integration scenarios c, d, e, f (task 13.1, Req 11.17)."""
from __future__ import annotations

import io
from urllib.parse import parse_qs, urlsplit

from PIL import Image
from sqlalchemy import select

from app.models import AuditRecord, Customer, Entry, Reminder
from tests.helpers.pages import make_page_with_row

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _customer_with_debt(db, source: str, name: str = "Ahmed", amount: int = 125000):
    customer = Customer(name=name)
    db.add(customer)
    db.flush()
    db.add(
        Entry(
            customer_id=customer.id, amount_paisa=amount, entry_type="udhaar",
            entry_date="2026-05-01", source=source, status="confirmed",
        )
    )
    db.commit()
    return customer


def _draft(client, customer_id: str):
    return client.post(
        "/reminders/drafts",
        json={"customer_id": customer_id, "language": "roman_urdu", "shop_name": "Bismillah Store"},
    )


def _statuses(db, customer_id: str) -> list[str]:
    return [r.status for r in db.scalars(select(Reminder).where(Reminder.customer_id == customer_id))]


def test_scenario_c_page_sourced_draft_edit_approve(reminder_client):
    c = reminder_client
    page = make_page_with_row(c.db, c.store, "png")
    customer = _customer_with_debt(c.db, page.source)

    drafted = _draft(c, customer.id)
    assert drafted.status_code == 201
    body = drafted.json()
    assert body["status"] == "draft" and body["share_link"] is None
    assert body["proof_available"] is True and body["proof_url"]
    rid = body["reminder_id"]

    new_text = "Salam Ahmed,\nplease pay when convenient & thanks."
    edited = c.patch(f"/reminders/{rid}", json={"message_text": new_text})
    assert edited.status_code == 200 and edited.json()["message_text"] == new_text

    approved = c.post(f"/reminders/{rid}/approve")
    assert approved.status_code == 200
    ab = approved.json()
    assert ab["status"] == "approved" and ab["delivery"] == "manual_share"
    assert ab["share_link"].startswith("https://wa.me/?text=")
    assert parse_qs(urlsplit(ab["share_link"]).query)["text"][0] == new_text
    assert ab["share"]["share_text"] == new_text
    assert ab["proof_url"] == f"/reminders/{rid}/proof"

    proof = c.get(ab["proof_url"])
    assert proof.status_code == 200
    assert proof.headers["content-type"] == "image/png"
    assert proof.content.startswith(PNG_SIGNATURE)
    with Image.open(io.BytesIO(proof.content)) as img:
        img.load()
        assert img.format == "PNG"


def test_scenario_d_manual_only_debt_has_no_proof(reminder_client):
    c = reminder_client
    customer = _customer_with_debt(c.db, "manual")

    r = _draft(c, customer.id)
    assert r.status_code == 201
    b = r.json()
    assert b["proof_available"] is False
    assert b["proof_url"] is None and b["proof_filename"] is None
    assert b["share"]["proof_url"] is None and b["share"]["proof_content_type"] is None
    assert "Rs. 1,250" in b["message_text"]  # fact sentence present
    assert "safhe ki tasveer" not in b["message_text"]  # no proof sentence

    proof = c.get(f"/reminders/{b['reminder_id']}/proof")
    assert proof.status_code == 404
    assert proof.json()["error_code"] == "PROOF_NOT_AVAILABLE"


def test_scenario_e_do_not_remind_blocks_draft_and_approve(reminder_client):
    c = reminder_client
    db = c.db

    # 1. A flagged customer cannot be drafted.
    flagged = _customer_with_debt(db, "manual", name="Flagged")
    assert c.put(
        f"/customers/{flagged.id}/reminder-settings", json={"do_not_remind": True}
    ).status_code == 200
    r = _draft(c, flagged.id)
    assert r.status_code == 409 and r.json()["error_code"] == "CUSTOMER_DO_NOT_REMIND"
    assert _statuses(db, flagged.id) == []

    # 2. A draft made earlier is discarded by the system when the flag is set.
    later = _customer_with_debt(db, "manual", name="Later")
    rid = _draft(c, later.id).json()["reminder_id"]
    assert c.put(
        f"/customers/{later.id}/reminder-settings", json={"do_not_remind": True}
    ).status_code == 200
    got = c.get(f"/reminders/{rid}").json()
    assert got["status"] == "discarded" and got["share_link"] is None
    audit = db.scalars(
        select(AuditRecord).where(AuditRecord.action_type == "reminder.discard")
    ).all()
    assert len(audit) == 1 and audit[0].actor == "system"
    approve = c.post(f"/reminders/{rid}/approve")
    assert approve.status_code == 409 and approve.json()["error_code"] == "REMINDER_NOT_DRAFT"

    # 3. A draft row inserted directly for a flagged customer is refused at approve.
    direct = _customer_with_debt(db, "manual", name="Direct")
    rid2 = _draft(c, direct.id).json()["reminder_id"]
    reminder = db.get(Reminder, rid2)
    from app.models import ReminderSettings

    db.add(ReminderSettings(customer_id=direct.id, do_not_remind=True))
    db.commit()
    approve2 = c.post(f"/reminders/{rid2}/approve")
    assert approve2.status_code == 409
    assert approve2.json()["error_code"] == "CUSTOMER_DO_NOT_REMIND"
    db.refresh(reminder)
    assert reminder.status == "draft" and reminder.share_link is None

    # No Reminder anywhere ended up approved.
    assert db.scalars(select(Reminder).where(Reminder.status == "approved")).all() == []


def test_scenario_f_stale_balance_rejected_and_draft_unchanged(reminder_client):
    c = reminder_client
    db = c.db
    customer = _customer_with_debt(db, "manual")
    rid = _draft(c, customer.id).json()["reminder_id"]
    before_text = c.get(f"/reminders/{rid}").json()["message_text"]

    db.add(
        Entry(
            customer_id=customer.id, amount_paisa=50000, entry_type="udhaar",
            entry_date="2026-05-20", source="manual", status="confirmed",
        )
    )
    db.commit()

    r = c.post(f"/reminders/{rid}/approve")
    assert r.status_code == 409
    body = r.json()
    assert body["error_code"] == "REMINDER_STALE"
    assert body["balance_paisa"] == 175000

    after = c.get(f"/reminders/{rid}").json()
    assert after["status"] == "draft" and after["share_link"] is None
    assert after["approved_at"] is None and after["message_text"] == before_text
    assert after["balance_paisa"] == 125000
    approvals = db.scalars(
        select(AuditRecord).where(AuditRecord.action_type == "reminder.approve")
    ).all()
    assert approvals == []
