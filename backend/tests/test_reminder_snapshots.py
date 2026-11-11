import json
from datetime import datetime, timezone

from app.models.reminder import Reminder
from app.models.reminder_settings import ReminderSettings
from app.reminders.snapshots import (
    reminder_snapshot,
    settings_snapshot,
    settings_snapshot_of,
)

PHONE = "923001234567"


def _reminder(approved: bool = False) -> Reminder:
    return Reminder(
        id="r1",
        customer_id="c1",
        status="approved" if approved else "draft",
        language="urdu",
        shop_name="Shop",
        message_text="hello",
        balance_paisa=125000,
        oldest_unpaid_date="2026-10-03",
        days_overdue=4,
        oldest_unpaid_entry_id="e1",
        proof_source="page:p:row1",
        proof_available=True,
        proof_filename="reminder-a-proof.png",
        share_link=f"https://wa.me/{PHONE}?text=x" if approved else None,
        approved_at=datetime(2026, 10, 7, tzinfo=timezone.utc) if approved else None,
    )


def test_settings_snapshot_keys_and_values():
    snap = settings_snapshot("c1", True, PHONE)
    assert snap == {"customer_id": "c1", "do_not_remind": True, "phone": PHONE}
    row = ReminderSettings(customer_id="c1", do_not_remind=False, phone=None)
    assert settings_snapshot_of(row) == {
        "customer_id": "c1",
        "do_not_remind": False,
        "phone": None,
    }


def test_reminder_snapshot_exact_keys_without_share_link_or_phone():
    snap = reminder_snapshot(_reminder(approved=True))
    assert set(snap) == {
        "id", "customer_id", "status", "language", "shop_name", "message_text",
        "balance_paisa", "oldest_unpaid_date", "days_overdue",
        "oldest_unpaid_entry_id", "proof_available", "proof_filename",
        "approved_at",
    }
    assert "share_link" not in snap
    assert PHONE not in json.dumps(snap)


def test_reminder_snapshot_json_serialisable():
    draft = reminder_snapshot(_reminder())
    assert draft["approved_at"] is None
    json.dumps(draft)
    approved = reminder_snapshot(_reminder(approved=True))
    assert approved["approved_at"] == "2026-10-07T00:00:00+00:00"
    assert isinstance(approved["balance_paisa"], int)
    json.dumps(approved)
