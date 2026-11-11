"""Share_Object contract across draft, discarded and approved Reminders (Req 5.20-5.23, 11.21)."""
from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest

from app.models import Customer, Entry, ReminderSettings
from tests.helpers.pages import make_page_with_row

PROOF_KEYS = ("proof_url", "proof_filename", "proof_content_type")


def _owing(client, source: str = "manual", name: str = "Ahmed"):
    c = Customer(name=name)
    client.db.add(c)
    client.db.flush()
    client.db.add(
        Entry(
            customer_id=c.id, amount_paisa=125000, entry_type="udhaar",
            entry_date="2026-05-01", source=source, status="confirmed",
        )
    )
    client.db.commit()
    return c


def _with_proof(client, name: str = "Ahmed"):
    page = make_page_with_row(client.db, client.store, "png")
    return _owing(client, page.source, name)


def _draft(client, customer_id) -> dict:
    r = client.post(
        "/reminders/drafts", json={"customer_id": customer_id, "language": "roman_urdu"}
    )
    assert r.status_code == 201
    return r.json()


def _decoded_text(link: str) -> str:
    return parse_qs(urlsplit(link).query)["text"][0]


def _assert_no_share(share: dict) -> None:
    assert share["share_link"] is None
    assert share["share_text"] is None


def test_draft_with_proof_has_proof_fields_but_no_share(reminder_client):
    c = _with_proof(reminder_client)
    d = _draft(reminder_client, c.id)
    _assert_no_share(d["share"])
    assert d["share"]["proof_url"] == f"/reminders/{d['reminder_id']}/proof"
    assert d["share"]["proof_filename"] == d["proof_filename"]
    assert d["share"]["proof_content_type"] == "image/png"


def test_discarded_with_proof_keeps_proof_fields_without_share(reminder_client):
    c = _with_proof(reminder_client)
    d = _draft(reminder_client, c.id)
    r = reminder_client.post(f"/reminders/{d['reminder_id']}/discard")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "discarded"
    _assert_no_share(body["share"])
    assert body["share"]["proof_url"] == f"/reminders/{d['reminder_id']}/proof"
    assert body["share"]["proof_filename"] == d["proof_filename"]
    assert body["share"]["proof_content_type"] == "image/png"


@pytest.mark.parametrize("with_phone", [True, False])
def test_approved_share_object_with_proof(reminder_client, with_phone):
    c = _with_proof(reminder_client)
    if with_phone:
        reminder_client.db.add(ReminderSettings(customer_id=c.id, phone="923001234567"))
        reminder_client.db.commit()
    d = _draft(reminder_client, c.id)
    rid = d["reminder_id"]
    edited = "Salam & shukriya\n100% + more #1 = ok"
    assert reminder_client.patch(
        f"/reminders/{rid}", json={"message_text": edited}
    ).status_code == 200

    approved = reminder_client.post(f"/reminders/{rid}/approve")
    assert approved.status_code == 200
    body = approved.json()
    share = body["share"]

    assert body["status"] == "approved" and body["delivery"] == "manual_share"
    assert share["share_text"] == edited
    assert share["share_link"] == body["share_link"]
    assert _decoded_text(share["share_link"]) == share["share_text"]
    path = urlsplit(share["share_link"]).path.strip("/")
    assert path == ("923001234567" if with_phone else "")
    assert share["proof_url"] == f"/reminders/{rid}/proof"
    assert share["proof_filename"] == body["proof_filename"] == d["proof_filename"]
    assert share["proof_content_type"] == "image/png"

    later = reminder_client.get(f"/reminders/{rid}").json()
    assert later["share"] == share
    assert later == body

    # The advertised proof_url actually serves the advertised file name.
    proof = reminder_client.get(share["proof_url"] + "?download=true")
    assert proof.status_code == 200
    assert proof.headers["content-type"] == "image/png"
    assert share["proof_filename"] in proof.headers["content-disposition"]


def test_without_proof_all_proof_fields_null_in_every_status(reminder_client):
    c = _owing(reminder_client)  # manual source: no Proof_Crop
    d = _draft(reminder_client, c.id)
    rid = d["reminder_id"]
    assert all(d["share"][k] is None for k in PROOF_KEYS)
    assert d["proof_url"] is None and d["proof_filename"] is None
    _assert_no_share(d["share"])

    approved = reminder_client.post(f"/reminders/{rid}/approve").json()
    share = approved["share"]
    assert all(share[k] is None for k in PROOF_KEYS)
    assert share["share_text"] == approved["message_text"]
    assert _decoded_text(share["share_link"]) == share["share_text"]
    assert reminder_client.get(f"/reminders/{rid}").json()["share"] == share


def test_discarded_without_proof_all_proof_fields_null(reminder_client):
    c = _owing(reminder_client)
    rid = _draft(reminder_client, c.id)["reminder_id"]
    body = reminder_client.post(f"/reminders/{rid}/discard").json()
    _assert_no_share(body["share"])
    assert all(body["share"][k] is None for k in PROOF_KEYS)


def test_share_text_is_text_at_approval_not_later_edits(reminder_client):
    c = _owing(reminder_client)
    rid = _draft(reminder_client, c.id)["reminder_id"]
    approved = reminder_client.post(f"/reminders/{rid}/approve").json()
    # An approved Reminder cannot be edited, so its Share_Object stays fixed.
    r = reminder_client.patch(f"/reminders/{rid}", json={"message_text": "changed"})
    assert r.status_code == 409 and r.json()["error_code"] == "REMINDER_NOT_DRAFT"
    assert reminder_client.get(f"/reminders/{rid}").json()["share"] == approved["share"]
