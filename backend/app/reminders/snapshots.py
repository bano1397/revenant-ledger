"""Audit snapshots for reminder settings and reminders.

The settings snapshot is the only place a phone number is audited. The
reminder snapshot leaves out ``share_link`` because that URL contains the phone.
"""
from typing import Any

from app.models.reminder import Reminder
from app.models.reminder_settings import ReminderSettings


def settings_snapshot(
    customer_id: str, do_not_remind: bool, phone: str | None
) -> dict[str, Any]:
    return {
        "customer_id": customer_id,
        "do_not_remind": bool(do_not_remind),
        "phone": phone,
    }


def settings_snapshot_of(row: ReminderSettings) -> dict[str, Any]:
    return settings_snapshot(row.customer_id, row.do_not_remind, row.phone)


def reminder_snapshot(r: Reminder) -> dict[str, Any]:
    return {
        "id": r.id,
        "customer_id": r.customer_id,
        "status": r.status,
        "language": r.language,
        "shop_name": r.shop_name,
        "message_text": r.message_text,
        "balance_paisa": r.balance_paisa,
        "oldest_unpaid_date": r.oldest_unpaid_date,
        "days_overdue": r.days_overdue,
        "oldest_unpaid_entry_id": r.oldest_unpaid_entry_id,
        "proof_available": bool(r.proof_available),
        "proof_filename": r.proof_filename,
        "approved_at": r.approved_at.isoformat() if r.approved_at else None,
    }
