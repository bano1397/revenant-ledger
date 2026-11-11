"""Reminder settings: Do_Not_Remind flag and WhatsApp phone (Req 1).

Every write is one transaction: the settings change, the discard of Open_Drafts
(when Do_Not_Remind turns on) and the Audit_Records commit or roll back together.
Nothing here logs customer values, and database error text never leaves this module.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.errors import app_error
from app.models import Customer
from app.reminders.phone import normalise_phone
from app.reminders.repository import ReminderRepository
from app.reminders.snapshots import reminder_snapshot, settings_snapshot
from app.schemas.reminder import ReminderSettingsBody, ReminderSettingsRead
from app.services.audit_writer import write_audit
from app.services.messages import ErrorCode, page_error, render

_UNSET = object()


def _require_customer(db: Session, customer_id: str) -> Customer:
    customer = db.get(Customer, customer_id)
    if customer is None or customer.deleted:
        raise page_error(404, ErrorCode.CUSTOMER_NOT_FOUND)
    return customer


def _view(customer_id: str, do_not_remind: bool, phone: str | None) -> ReminderSettingsRead:
    return ReminderSettingsRead(
        customer_id=customer_id,
        do_not_remind=do_not_remind,
        phone=phone,
        has_phone=phone is not None,
    )


def _not_saved() -> Exception:
    _, ur = render(ErrorCode.INTERNAL_ERROR)
    return app_error(
        500,
        str(ErrorCode.INTERNAL_ERROR),
        "The settings were not saved",
        extra={"message_ur": ur},
    )


def get_settings_view(db: Session, customer_id: str) -> ReminderSettingsRead:
    _require_customer(db, customer_id)
    row = ReminderRepository(db).get_settings(customer_id)
    if row is None:
        return _view(customer_id, False, None)
    return _view(customer_id, bool(row.do_not_remind), row.phone)


def _apply_change(
    db: Session,
    customer_id: str,
    new_dnr: bool,
    new_phone: str | None,
    actor: str,
) -> bool:
    """Write the change, discards and audits. No commit. False when nothing changed."""
    repo = ReminderRepository(db)
    row = repo.get_settings(customer_id)
    old_dnr = bool(row.do_not_remind) if row is not None else False
    old_phone = row.phone if row is not None else None
    before = settings_snapshot(customer_id, old_dnr, old_phone)
    after = settings_snapshot(customer_id, new_dnr, new_phone)
    if before == after:
        return False

    repo.upsert_settings(customer_id, new_dnr, new_phone)

    if new_dnr and not old_dnr:
        for draft in repo.open_drafts_for(customer_id):
            snap_before = reminder_snapshot(draft)
            draft.status = "discarded"
            db.flush()
            write_audit(
                db, "reminder.discard", draft.id, "reminder", "system",
                snap_before, reminder_snapshot(draft),
            )

    write_audit(
        db, "reminder_settings.update", customer_id, "reminder_settings", actor,
        before, after,
    )
    return True


def update_settings(
    db: Session,
    customer_id: str,
    body: ReminderSettingsBody,
    default_country_code: str = "92",
) -> ReminderSettingsRead:
    _require_customer(db, customer_id)

    fields = set(getattr(body, "model_fields_set", set()))
    dnr: Any = getattr(body, "do_not_remind", None) if "do_not_remind" in fields else _UNSET
    if dnr is _UNSET or not isinstance(dnr, bool):
        raise page_error(422, ErrorCode.VALIDATION_ERROR)

    repo = ReminderRepository(db)
    existing = repo.get_settings(customer_id)
    stored_phone = existing.phone if existing is not None else None

    if "phone" not in fields:
        new_phone = stored_phone
    else:
        raw = body.phone
        if raw is None:
            new_phone = None
        elif isinstance(raw, str):
            new_phone = normalise_phone(raw, default_country_code)
            if new_phone is None:
                raise page_error(422, ErrorCode.INVALID_PHONE)
        else:
            raise page_error(422, ErrorCode.INVALID_PHONE)

    try:
        changed = _apply_change(db, customer_id, dnr, new_phone, "shopkeeper")
        if changed:
            db.commit()
    except Exception:
        db.rollback()
        raise _not_saved() from None
    return _view(customer_id, dnr, new_phone)


def carry_do_not_remind(db: Session, source_id: str, target_id: str) -> None:
    """Merge hook (Req 1.13). Runs inside the merge transaction; never commits."""
    repo = ReminderRepository(db)
    source = repo.get_settings(source_id)
    if source is None or not source.do_not_remind:
        return
    target = repo.get_settings(target_id)
    if target is not None and target.do_not_remind:
        return
    phone = target.phone if target is not None else None
    _apply_change(db, target_id, True, phone, "system")
