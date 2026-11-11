"""API tests for POST /reminders/drafts, GET /reminders, GET /reminders/{id}."""
from __future__ import annotations

import pytest

from app.models import Customer, Entry, ReminderSettings


def _owing(db, name: str = "Ahmed", amount: int = 125000, day: str = "2026-05-01"):
    c = Customer(name=name)
    db.add(c)
    db.flush()
    db.add(
        Entry(
            customer_id=c.id, amount_paisa=amount, entry_type="udhaar",
            entry_date=day, source="manual", status="confirmed",
        )
    )
    db.commit()
    return c


def _draft(client, customer_id, **extra):
    return client.post(
        "/reminders/drafts",
        json={"customer_id": customer_id, "language": "roman_urdu", **extra},
    )


def test_draft_returns_201_full_body(reminder_client):
    c = _owing(reminder_client.db)
    r = _draft(reminder_client, c.id)
    assert r.status_code == 201
    b = r.json()
    assert b["status"] == "draft" and b["customer_name"] == "Ahmed"
    assert b["share_link"] is None and b["share"]["share_link"] is None
    assert b["direction"] == "ltr" and b["balance_paisa"] == 125000
    assert b["proof_url"] is None and b["delivery"] is None
    assert "Rs. 1,250" in b["message_text"]


def test_draft_urdu_direction(reminder_client):
    c = _owing(reminder_client.db)
    r = reminder_client.post(
        "/reminders/drafts", json={"customer_id": c.id, "language": "urdu"}
    )
    assert r.json()["direction"] == "rtl"


@pytest.mark.parametrize(
    "body,status,code",
    [
        ({"language": "urdu"}, 422, "INVALID_REQUEST"),
        ({"customer_id": "x", "language": "klingon"}, 422, "INVALID_LANGUAGE"),
        ({"customer_id": "nope", "language": "urdu"}, 404, "CUSTOMER_NOT_FOUND"),
        ({"customer_id": "x", "language": "urdu", "balance_paisa": 1.5}, 422, "VALIDATION_ERROR"),
    ],
)
def test_draft_errors(reminder_client, body, status, code):
    r = reminder_client.post("/reminders/drafts", json=body)
    assert r.status_code == status
    assert r.json()["error_code"] == code


def test_draft_do_not_remind_and_no_balance(reminder_client):
    db = reminder_client.db
    c = _owing(db)
    db.add(ReminderSettings(customer_id=c.id, do_not_remind=True))
    db.commit()
    r = _draft(reminder_client, c.id)
    assert r.status_code == 409 and r.json()["error_code"] == "CUSTOMER_DO_NOT_REMIND"
    empty = Customer(name="Zero")
    db.add(empty)
    db.commit()
    r = _draft(reminder_client, empty.id)
    assert r.status_code == 409 and r.json()["error_code"] == "NO_BALANCE_DUE"


def test_draft_already_open_carries_reminder_id(reminder_client):
    c = _owing(reminder_client.db)
    first = _draft(reminder_client, c.id).json()
    r = _draft(reminder_client, c.id)
    assert r.status_code == 409
    assert r.json()["error_code"] == "DRAFT_ALREADY_OPEN"
    assert r.json()["reminder_id"] == first["reminder_id"]
    assert r.json()["message_ur"]


def test_get_one_and_404(reminder_client):
    c = _owing(reminder_client.db)
    created = _draft(reminder_client, c.id).json()
    got = reminder_client.get(f"/reminders/{created['reminder_id']}")
    assert got.status_code == 200 and got.json() == created
    missing = reminder_client.get("/reminders/nope")
    assert missing.status_code == 404
    assert missing.json()["error_code"] == "REMINDER_NOT_FOUND"


def test_list_filters_and_pagination(reminder_client):
    db = reminder_client.db
    a, b = _owing(db, "A"), _owing(db, "B")
    ra = _draft(reminder_client, a.id).json()
    _draft(reminder_client, b.id)
    body = reminder_client.get("/reminders").json()
    assert set(body) == {"items", "total", "limit", "offset"} and body["total"] == 2
    only_a = reminder_client.get(f"/reminders?customer_id={a.id}").json()
    assert [i["reminder_id"] for i in only_a["items"]] == [ra["reminder_id"]]
    assert reminder_client.get("/reminders?status=approved").json()["total"] == 0
    page = reminder_client.get("/reminders?limit=1&offset=1").json()
    assert len(page["items"]) == 1 and page["total"] == 2


@pytest.mark.parametrize(
    "query,code",
    [("status=sent", "INVALID_STATUS"), ("limit=0", "INVALID_PAGINATION"),
     ("offset=-1", "INVALID_PAGINATION")],
)
def test_list_errors(reminder_client, query, code):
    r = reminder_client.get(f"/reminders?{query}")
    assert r.status_code == 422 and r.json()["error_code"] == code
    assert "items" not in r.json()


def test_fixed_paths_declared_before_id_route():
    from app.routers.reminders import router

    paths = [r.path for r in router.routes]
    id_pos = paths.index("/reminders/{reminder_id}")
    assert paths.index("/reminders/candidates") < id_pos
    assert paths.index("/reminders/drafts") < id_pos


# ---- write routes: PATCH, discard, approve -------------------------------


def test_patch_stores_text_exactly(reminder_client):
    c = _owing(reminder_client.db)
    rid = _draft(reminder_client, c.id).json()["reminder_id"]
    text = "  salam\n\nشکریہ  "
    r = reminder_client.patch(f"/reminders/{rid}", json={"message_text": text})
    assert r.status_code == 200 and r.json()["message_text"] == text


@pytest.mark.parametrize("text", ["   ", "x" * 1001, 5, None])
def test_patch_invalid_text(reminder_client, text):
    c = _owing(reminder_client.db)
    rid = _draft(reminder_client, c.id).json()["reminder_id"]
    r = reminder_client.patch(f"/reminders/{rid}", json={"message_text": text})
    assert r.status_code == 422 and r.json()["error_code"] == "MESSAGE_TEXT_INVALID"


def test_discard_returns_null_link(reminder_client):
    c = _owing(reminder_client.db)
    rid = _draft(reminder_client, c.id).json()["reminder_id"]
    r = reminder_client.post(f"/reminders/{rid}/discard")
    assert r.status_code == 200
    b = r.json()
    assert b["status"] == "discarded" and b["share_link"] is None
    assert b["share"]["share_text"] is None


def test_approve_returns_link_and_delivery(reminder_client):
    c = _owing(reminder_client.db)
    reminder_client.put(
        f"/customers/{c.id}/reminder-settings",
        json={"do_not_remind": False, "phone": "0300 1234567"},
    )
    d = _draft(reminder_client, c.id).json()
    r = reminder_client.post(f"/reminders/{d['reminder_id']}/approve")
    assert r.status_code == 200
    b = r.json()
    assert b["status"] == "approved" and b["delivery"] == "manual_share"
    assert b["share_link"].startswith("https://wa.me/923001234567?text=")
    assert b["share"]["share_text"] == b["message_text"]
    assert b["approved_at"] is not None
    assert reminder_client.get(f"/reminders/{d['reminder_id']}").json() == b


@pytest.mark.parametrize("action", ["patch", "discard", "approve"])
def test_write_routes_404_for_unknown(reminder_client, action):
    if action == "patch":
        r = reminder_client.patch("/reminders/nope", json={"message_text": "x"})
    else:
        r = reminder_client.post(f"/reminders/nope/{action}")
    assert r.status_code == 404 and r.json()["error_code"] == "REMINDER_NOT_FOUND"


@pytest.mark.parametrize("action", ["patch", "discard", "approve"])
def test_write_routes_409_when_not_draft(reminder_client, action):
    c = _owing(reminder_client.db)
    rid = _draft(reminder_client, c.id).json()["reminder_id"]
    reminder_client.post(f"/reminders/{rid}/discard")
    if action == "patch":
        r = reminder_client.patch(f"/reminders/{rid}", json={"message_text": "x"})
    else:
        r = reminder_client.post(f"/reminders/{rid}/{action}")
    assert r.status_code == 409 and r.json()["error_code"] == "REMINDER_NOT_DRAFT"


def test_approve_do_not_remind(reminder_client):
    db = reminder_client.db
    c = _owing(db)
    rid = _draft(reminder_client, c.id).json()["reminder_id"]
    db.add(ReminderSettings(customer_id=c.id, do_not_remind=True))
    db.commit()
    r = reminder_client.post(f"/reminders/{rid}/approve")
    assert r.status_code == 409 and r.json()["error_code"] == "CUSTOMER_DO_NOT_REMIND"
    assert reminder_client.get(f"/reminders/{rid}").json()["status"] == "draft"


def test_approve_customer_deleted(reminder_client):
    db = reminder_client.db
    c = _owing(db)
    rid = _draft(reminder_client, c.id).json()["reminder_id"]
    c.deleted = True
    db.commit()
    r = reminder_client.post(f"/reminders/{rid}/approve")
    assert r.status_code == 404 and r.json()["error_code"] == "CUSTOMER_NOT_FOUND"


def test_approve_stale_carries_current_balance(reminder_client):
    db = reminder_client.db
    c = _owing(db)
    rid = _draft(reminder_client, c.id).json()["reminder_id"]
    db.add(
        Entry(
            customer_id=c.id, amount_paisa=50000, entry_type="udhaar",
            entry_date="2026-06-01", source="manual", status="confirmed",
        )
    )
    db.commit()
    r = reminder_client.post(f"/reminders/{rid}/approve")
    assert r.status_code == 409
    assert r.json()["error_code"] == "REMINDER_STALE"
    assert r.json()["balance_paisa"] == 175000
    got = reminder_client.get(f"/reminders/{rid}").json()
    assert got["status"] == "draft" and got["share_link"] is None


def test_no_bulk_or_send_routes():
    from app.main import app

    for route in app.routes:
        path = getattr(route, "path", "")
        assert not any(w in path for w in ("approve-all", "bulk", "send")), path
