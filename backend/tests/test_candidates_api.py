"""API tests for GET /reminders/candidates."""
from __future__ import annotations

import time

import pytest

from app.models import Customer, Entry


def _owing(db, name: str, amount: int = 1000, day: str = "2026-05-01") -> Customer:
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


def test_response_shape(reminder_client):
    c = _owing(reminder_client.db, "Ahmed", 125000)
    r = reminder_client.get("/reminders/candidates")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"items", "total", "limit", "offset"}
    assert body["total"] == 1 and body["limit"] == 50 and body["offset"] == 0
    item = body["items"][0]
    assert item["customer_id"] == c.id
    assert item["balance_paisa"] == 125000
    assert item["oldest_unpaid_date"] == "2026-05-01"
    assert item["days_overdue"] == 45  # fixed clock 2026-06-15
    assert item["do_not_remind"] is False
    assert item["has_phone"] is False
    assert item["proof_available"] is False
    assert item["last_approved_at"] is None and item["open_draft_id"] is None


@pytest.mark.parametrize(
    "query",
    ["limit=0", "limit=201", "limit=abc", "limit=1.5", "offset=-1", "offset=x", "limit="],
)
def test_bad_pagination(reminder_client, query):
    _owing(reminder_client.db, "A")
    r = reminder_client.get(f"/reminders/candidates?{query}")
    assert r.status_code == 422
    body = r.json()
    assert body["error_code"] == "INVALID_PAGINATION"
    assert "items" not in body


def test_empty_ledger(reminder_client):
    r = reminder_client.get("/reminders/candidates")
    assert r.status_code == 200
    assert r.json()["items"] == [] and r.json()["total"] == 0


def test_not_captured_by_reminder_id_route(reminder_client):
    r = reminder_client.get("/reminders/candidates")
    assert r.status_code == 200
    assert r.json().get("error_code") != "REMINDER_NOT_FOUND"


def test_pagination_slices(reminder_client):
    for n in "ABC":
        _owing(reminder_client.db, n)
    r = reminder_client.get("/reminders/candidates?limit=2&offset=1").json()
    assert r["total"] == 3 and len(r["items"]) == 2
    assert [i["customer_name"] for i in r["items"]] == ["B", "C"]


def test_thousand_customers_fast(reminder_client):
    db = reminder_client.db
    for i in range(1000):
        c = Customer(name=f"Cust {i:04d}")
        db.add(c)
        db.flush()
        db.add(
            Entry(
                customer_id=c.id, amount_paisa=100 + i, entry_type="udhaar",
                entry_date="2026-05-01", source="manual", status="confirmed",
            )
        )
    db.commit()
    start = time.perf_counter()
    r = reminder_client.get("/reminders/candidates?limit=200")
    elapsed = time.perf_counter() - start
    assert r.status_code == 200 and r.json()["total"] == 1000
    assert elapsed < 0.5
