"""Proof endpoint: GET /reminders/{reminder_id}/proof (task 5.5, Req 11.19)."""
from __future__ import annotations

import io

import pytest
from PIL import Image

from app.models.customer import Customer
from app.models.entry import Entry
from app.models.reminder import Reminder
from app.reminders.slug import proof_filename
from tests.helpers.pages import make_page_with_row

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _make_reminder(db, source: str, name: str = "Ahmed Ali", with_proof: bool = True):
    customer = Customer(name=name)
    db.add(customer)
    db.flush()
    entry = Entry(
        customer_id=customer.id,
        amount_paisa=125000,
        entry_type="udhaar",
        entry_date="2026-01-10",
        source=source,
        status="confirmed",
    )
    db.add(entry)
    db.flush()
    filename = proof_filename(name, customer.id) if with_proof else None
    reminder = Reminder(
        customer_id=customer.id,
        status="draft",
        language="roman_urdu",
        message_text="hello",
        balance_paisa=125000,
        oldest_unpaid_date="2026-01-10",
        days_overdue=10,
        oldest_unpaid_entry_id=entry.id,
        proof_source=source,
        proof_available=with_proof,
        proof_filename=filename,
    )
    db.add(reminder)
    db.commit()
    return customer, entry, reminder


@pytest.mark.parametrize("fmt", ["png", "jpeg", "webp"])
def test_proof_inline_and_download(reminder_client, fmt):
    c = reminder_client
    page = make_page_with_row(c.db, c.store, fmt)
    _, _, reminder = _make_reminder(c.db, page.source)
    expected_name = reminder.proof_filename

    inline = c.get(f"/reminders/{reminder.id}/proof")
    assert inline.status_code == 200
    assert inline.headers["content-type"] == "image/png"
    assert inline.headers["cache-control"] == "private, no-store"
    assert inline.content.startswith(PNG_SIGNATURE)
    with Image.open(io.BytesIO(inline.content)) as img:
        img.load()
        assert img.format == "PNG"
    disp = inline.headers["content-disposition"]
    assert disp.startswith("inline")
    assert f'filename="{expected_name}"' in disp

    download = c.get(f"/reminders/{reminder.id}/proof?download=true")
    assert download.status_code == 200
    assert download.headers["content-type"] == "image/png"
    assert download.headers["cache-control"] == "private, no-store"
    disp = download.headers["content-disposition"]
    assert disp.startswith("attachment")
    assert f'filename="{expected_name}"' in disp
    assert "filename*=UTF-8''" in disp
    assert download.content == inline.content


def test_proof_not_available_for_manual_source(reminder_client):
    c = reminder_client
    _, _, reminder = _make_reminder(c.db, "manual", with_proof=False)
    r = c.get(f"/reminders/{reminder.id}/proof")
    assert r.status_code == 404
    assert r.json()["error_code"] == "PROOF_NOT_AVAILABLE"
    assert r.headers["content-type"].startswith("application/json")


def test_proof_not_available_for_missing_row(reminder_client):
    c = reminder_client
    page = make_page_with_row(c.db, c.store, "png")
    missing = f"page:{page.page_id}:row99"
    _, _, reminder = _make_reminder(c.db, missing)
    r = c.get(f"/reminders/{reminder.id}/proof")
    assert r.status_code == 404
    assert r.json()["error_code"] == "PROOF_NOT_AVAILABLE"


def test_proof_not_available_for_missing_image(reminder_client):
    c = reminder_client
    page = make_page_with_row(c.db, c.store, "png", store_image=False)
    _, _, reminder = _make_reminder(c.db, page.source)
    r = c.get(f"/reminders/{reminder.id}/proof")
    assert r.status_code == 404
    assert r.json()["error_code"] == "PROOF_NOT_AVAILABLE"


def test_proof_not_available_for_undecodable_image(reminder_client):
    c = reminder_client
    page = make_page_with_row(c.db, c.store, "png")
    c.store.save(page.image_key, b"this is not an image")
    _, _, reminder = _make_reminder(c.db, page.source)
    r = c.get(f"/reminders/{reminder.id}/proof")
    assert r.status_code == 404
    assert r.json()["error_code"] == "PROOF_NOT_AVAILABLE"
    assert PNG_SIGNATURE not in r.content


def test_reminder_not_found(reminder_client):
    r = reminder_client.get("/reminders/does-not-exist/proof")
    assert r.status_code == 404
    assert r.json()["error_code"] == "REMINDER_NOT_FOUND"
    assert PNG_SIGNATURE not in r.content


def test_proof_pinned_when_current_oldest_entry_changes(reminder_client):
    c = reminder_client
    page = make_page_with_row(c.db, c.store, "png")
    customer, _, reminder = _make_reminder(c.db, page.source)
    before = c.get(f"/reminders/{reminder.id}/proof").content

    # A newer page-sourced debt for another page does not change the pinned proof.
    other = make_page_with_row(c.db, c.store, "jpeg")
    c.db.add(
        Entry(
            customer_id=customer.id,
            amount_paisa=5000,
            entry_type="udhaar",
            entry_date="2025-12-01",  # now the oldest unpaid entry
            source=other.source,
            status="confirmed",
        )
    )
    c.db.commit()

    after = c.get(f"/reminders/{reminder.id}/proof").content
    assert after == before


def test_filename_unchanged_after_customer_rename(reminder_client):
    c = reminder_client
    page = make_page_with_row(c.db, c.store, "png")
    customer, _, reminder = _make_reminder(c.db, page.source, name="Ahmed Ali")
    first = c.get(f"/reminders/{reminder.id}/proof").headers["content-disposition"]

    customer.name = "Completely Different"
    c.db.commit()

    second = c.get(f"/reminders/{reminder.id}/proof").headers["content-disposition"]
    assert first == second
    assert "ahmed-ali" in second
