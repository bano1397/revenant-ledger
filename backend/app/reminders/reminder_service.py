"""Reminder service: draft, edit, discard, approve, read.

Each operation is one function. Every write is one transaction: the change and
its Audit_Record commit together, and any ``SQLAlchemyError`` rolls back and
becomes ``INTERNAL_ERROR`` without the SQLAlchemy text (it can carry bound
parameters such as names). Nothing here logs customer values.

Later tasks append ``edit``, ``discard``, ``approve``, ``get`` and
``list_reminders`` below ``draft``; the shared helpers live at the top.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.entry import Entry
from app.models.reminder import Reminder
from app.reminders.message_builder import build_message
from app.reminders.message_templates import TemplateError
from app.reminders.proof import resolve_proof
from app.reminders.repository import ReminderRepository
from app.reminders.share import build_share_link
from app.reminders.slug import proof_filename
from app.reminders.snapshots import reminder_snapshot
from app.reminders.validation import (
    reject_bad_money_fields,
    validate_draft_body,
    validate_language,
    validate_message_text,
    validate_status_filter,
)
from app.schemas.page_review import Paginated
from app.schemas.reminder import ReminderRead, reminder_read
from app.services.audit_writer import write_audit
from app.services.balance import fifo_summary, record_from_summary
from app.services.image_store import ImageStore
from app.services.messages import ErrorCode, page_error

if TYPE_CHECKING:
    from app.dependencies import Pagination

logger = logging.getLogger(__name__)

ACTOR_SHOPKEEPER = "shopkeeper"
RECORD_TYPE = "reminder"


# --- shared helpers ----------------------------------------------------------
def internal_error() -> HTTPException:
    """Generic 500 with no database text."""
    return page_error(500, ErrorCode.INTERNAL_ERROR)


def _log_failure(operation: str, exc: BaseException) -> None:
    # Class name only: messages may contain customer values.
    logger.error("reminder %s failed: %s", operation, type(exc).__name__)


def _body_value(body: Any, name: str, default: Any = None) -> Any:
    """Read a field from a lenient pydantic model or a plain dict."""
    if isinstance(body, dict):
        return body.get(name, default)
    if name not in set(getattr(body, "model_fields_set", set())):
        return default
    return getattr(body, name, default)


def _active_customer(db: Session, customer_id: str) -> Customer | None:
    customer = db.get(Customer, customer_id)
    if customer is None or customer.deleted:
        return None
    return customer


def _confirmed_entries(db: Session, customer_id: str) -> list[Entry]:
    return list(
        db.scalars(
            select(Entry).where(
                Entry.customer_id == customer_id,
                Entry.status == "confirmed",
                Entry.deleted.is_(False),
            )
        ).all()
    )


# --- draft -------------------------------------------------------------------
def draft(db: Session, store: ImageStore, today: date, body: Any) -> Reminder:
    """Create a Reminder in status ``draft`` (Req 3.1 to 3.18, 4.1 to 4.3, 4.14).

    Validation order (Req 3.23): money fields, then 22 (INVALID_REQUEST),
    2 (INVALID_LANGUAGE), 3 (CUSTOMER_NOT_FOUND), 4 (CUSTOMER_DO_NOT_REMIND),
    5 (NO_BALANCE_DUE), 6 (DRAFT_ALREADY_OPEN).
    The draft changes no Entry, Customer, Alias or Page_Row and calls no
    language model; the text comes from the fixed templates.
    """
    reject_bad_money_fields(body)
    valid = validate_draft_body(body)
    language = validate_language(_body_value(body, "language"))

    repo = ReminderRepository(db)
    customer = _active_customer(db, valid.customer_id)
    if customer is None:
        raise page_error(404, ErrorCode.CUSTOMER_NOT_FOUND)

    settings = repo.get_settings(customer.id)
    if settings is not None and settings.do_not_remind:
        raise page_error(409, ErrorCode.CUSTOMER_DO_NOT_REMIND)

    summary = fifo_summary(_confirmed_entries(db, customer.id))
    oldest = summary.oldest_unpaid
    if summary.balance_paisa <= 0 or oldest is None:
        raise page_error(409, ErrorCode.NO_BALANCE_DUE)

    existing = repo.open_draft_for(customer.id)
    if existing is not None:
        raise _already_open(existing.id)

    record = record_from_summary(customer.id, customer.name, summary, today)
    proof = resolve_proof(db, store, oldest.source)
    has_proof = proof is not None

    try:
        message = build_message(
            language,
            customer_name=customer.name,
            amount_paisa=summary.balance_paisa,
            oldest_unpaid_date=oldest.entry_date,
            shop_name=valid.shop_name,
            include_proof_sentence=valid.include_proof_note and has_proof,
        )
    except TemplateError as exc:
        _log_failure("draft", exc)
        raise internal_error() from None

    reminder = Reminder(
        customer_id=customer.id,
        status="draft",
        language=language,
        shop_name=valid.shop_name,
        include_proof_note=valid.include_proof_note,
        message_text=message.text,
        balance_paisa=summary.balance_paisa,
        oldest_unpaid_date=oldest.entry_date,
        days_overdue=record.days_overdue,
        oldest_unpaid_entry_id=oldest.id,
        proof_source=oldest.source,
        proof_available=has_proof,
        proof_filename=proof_filename(customer.name, customer.id) if has_proof else None,
    )
    customer_id = customer.id
    try:
        db.add(reminder)
        db.flush()
        write_audit(
            db,
            "reminder.draft",
            reminder.id,
            RECORD_TYPE,
            ACTOR_SHOPKEEPER,
            None,
            reminder_snapshot(reminder),
        )
        db.commit()
    except IntegrityError as exc:
        # The partial unique index lost a race with a concurrent draft.
        db.rollback()
        winner = ReminderRepository(db).open_draft_for(customer_id)
        if winner is not None:
            raise _already_open(winner.id) from None
        _log_failure("draft", exc)
        raise internal_error() from None
    except SQLAlchemyError as exc:
        db.rollback()
        _log_failure("draft", exc)
        raise internal_error() from None
    db.refresh(reminder)
    return reminder


def _already_open(reminder_id: str) -> HTTPException:
    return page_error(
        409, ErrorCode.DRAFT_ALREADY_OPEN, extra={"reminder_id": reminder_id}
    )


# --- edit and discard --------------------------------------------------------
def _draft_or_error(db: Session, reminder_id: str) -> Reminder:
    """404 REMINDER_NOT_FOUND, then 409 REMINDER_NOT_DRAFT (Req 5.6, 5.18)."""
    reminder = ReminderRepository(db).get(reminder_id)
    if reminder is None:
        raise page_error(404, ErrorCode.REMINDER_NOT_FOUND)
    if reminder.status != "draft":
        raise page_error(409, ErrorCode.REMINDER_NOT_DRAFT)
    return reminder


def edit(db: Session, reminder_id: str, body: Any) -> Reminder:
    """Replace the message text of a draft, exactly as supplied (Req 5.1 to 5.3).

    Order: REMINDER_NOT_FOUND, REMINDER_NOT_DRAFT, MESSAGE_TEXT_INVALID.
    An identical text writes nothing (no update, no Audit_Record).
    """
    reminder = _draft_or_error(db, reminder_id)
    text = validate_message_text(_body_value(body, "message_text"))
    if text == reminder.message_text:
        return reminder
    before = {"message_text": reminder.message_text}
    try:
        reminder.message_text = text
        db.flush()
        write_audit(
            db,
            "reminder.edit",
            reminder.id,
            RECORD_TYPE,
            ACTOR_SHOPKEEPER,
            before,
            {"message_text": text},
        )
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        _log_failure("edit", exc)
        raise internal_error() from None
    db.refresh(reminder)
    return reminder


def discard(db: Session, reminder_id: str) -> Reminder:
    """Set a draft to ``discarded`` with one audit (Req 5.4). No Share_Link."""
    reminder = _draft_or_error(db, reminder_id)
    before = reminder_snapshot(reminder)
    try:
        reminder.status = "discarded"
        db.flush()
        write_audit(
            db,
            "reminder.discard",
            reminder.id,
            RECORD_TYPE,
            ACTOR_SHOPKEEPER,
            before,
            reminder_snapshot(reminder),
        )
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        _log_failure("discard", exc)
        raise internal_error() from None
    db.refresh(reminder)
    return reminder


# --- approve -----------------------------------------------------------------
def approve(db: Session, today: date, reminder_id: str) -> Reminder:
    """Approve one draft and create its Share_Link (Req 5.5 to 5.19).

    Check order (Req 5.19): REMINDER_NOT_FOUND, REMINDER_NOT_DRAFT,
    CUSTOMER_NOT_FOUND, CUSTOMER_DO_NOT_REMIND, REMINDER_STALE. The status
    change, the link and the Audit_Record commit in one transaction. Nothing is
    sent: the shopkeeper's client shares the link on a user gesture.
    """
    repo = ReminderRepository(db)
    reminder = _draft_or_error(db, reminder_id)

    customer = _active_customer(db, reminder.customer_id)
    if customer is None:
        raise page_error(404, ErrorCode.CUSTOMER_NOT_FOUND)

    settings = repo.get_settings(customer.id)
    if settings is not None and settings.do_not_remind:
        raise page_error(409, ErrorCode.CUSTOMER_DO_NOT_REMIND)

    summary = fifo_summary(_confirmed_entries(db, customer.id))
    oldest = summary.oldest_unpaid
    if (
        oldest is None
        or summary.balance_paisa != reminder.balance_paisa
        or oldest.entry_date != reminder.oldest_unpaid_date
    ):
        raise page_error(
            409,
            ErrorCode.REMINDER_STALE,
            extra={"balance_paisa": summary.balance_paisa},
        )

    phone = settings.phone if settings is not None else None
    before = reminder_snapshot(reminder)
    link = build_share_link(reminder.message_text, phone)
    approved_at = datetime.now(timezone.utc)
    try:
        if not repo.approve_if_draft(reminder.id, approved_at, link):
            # Another request approved or discarded it first.
            db.rollback()
            raise page_error(409, ErrorCode.REMINDER_NOT_DRAFT)
        write_audit(
            db,
            "reminder.approve",
            reminder.id,
            RECORD_TYPE,
            ACTOR_SHOPKEEPER,
            before,
            reminder_snapshot(reminder),
        )
        db.commit()
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        _log_failure("approve", exc)
        raise internal_error() from None
    db.refresh(reminder)
    return reminder


# --- read --------------------------------------------------------------------
def _customer_name(db: Session, customer_id: str) -> str:
    """Name of the Customer, including a soft-deleted one (history stays readable)."""
    customer = db.get(Customer, customer_id)
    return customer.name if customer is not None else ""


def get(db: Session, reminder_id: str) -> ReminderRead:
    """One Reminder with its Share_Object (Req 3.19, 3.20)."""
    reminder = ReminderRepository(db).get(reminder_id)
    if reminder is None:
        raise page_error(404, ErrorCode.REMINDER_NOT_FOUND)
    return reminder_read(reminder, _customer_name(db, reminder.customer_id))


def list_reminders(
    db: Session,
    status: str | None,
    customer_id: str | None,
    pagination: "Pagination",
) -> Paginated[ReminderRead]:
    """Reminders newest first, optionally filtered (Req 3.21, 3.24).

    An unknown ``status`` gives INVALID_STATUS. ``total`` counts the filtered
    Reminders before ``limit`` and ``offset`` are applied.
    """
    status = validate_status_filter(status)
    items, total = ReminderRepository(db).list(
        status, customer_id, pagination.limit, pagination.offset
    )
    names = {
        cid: name
        for cid, name in db.execute(
            select(Customer.id, Customer.name).where(
                Customer.id.in_({r.customer_id for r in items})
            )
        ).all()
    }
    return Paginated[ReminderRead](
        items=[reminder_read(r, names.get(r.customer_id, "")) for r in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )
