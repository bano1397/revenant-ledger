"""Schemas for reminder settings, reminders and reminder candidates.

Request bodies are lenient on purpose: fields are ``Any`` and presence is read
from ``model_fields_set``, so the services can validate in the order the
requirements demand. Money is integer paisa everywhere.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict

from app.reminders import share as share_module

ReminderStatus = Literal["draft", "approved", "discarded"]
ReminderLang = Literal["urdu", "roman_urdu"]


# ---------------------------------------------------------------- requests
class ReminderSettingsBody(BaseModel):
    model_config = ConfigDict(extra="allow")

    do_not_remind: Any = None
    phone: Any = None


class DraftBody(BaseModel):
    model_config = ConfigDict(extra="allow")

    customer_id: Any = None
    language: Any = None
    shop_name: Any = None
    include_proof_note: Any = True  # absent means true


class EditBody(BaseModel):
    model_config = ConfigDict(extra="allow")

    message_text: Any = None


# --------------------------------------------------------------- responses
class ReminderSettingsRead(BaseModel):
    customer_id: str
    do_not_remind: bool
    phone: str | None
    has_phone: bool


class ShareObject(BaseModel):
    """Pydantic view of ``reminders.share.ShareObject`` (validated from it)."""

    model_config = ConfigDict(from_attributes=True)

    share_link: str | None
    share_text: str | None
    proof_url: str | None
    proof_filename: str | None
    proof_content_type: Literal["image/png"] | None


class ReminderRead(BaseModel):
    reminder_id: str
    customer_id: str
    customer_name: str
    status: ReminderStatus
    language: ReminderLang
    direction: Literal["rtl", "ltr"]
    shop_name: str | None
    include_proof_note: bool
    message_text: str
    balance_paisa: int
    oldest_unpaid_date: str
    days_overdue: int
    proof_available: bool
    proof_url: str | None
    proof_filename: str | None
    share_link: str | None
    share: ShareObject
    approved_at: datetime | None
    delivery: Literal["manual_share"] | None
    created_at: datetime


class CandidateRead(BaseModel):
    customer_id: str
    customer_name: str
    balance_paisa: int
    oldest_unpaid_date: str
    days_overdue: int
    has_phone: bool
    do_not_remind: bool
    proof_available: bool
    last_approved_at: datetime | None
    open_draft_id: str | None


# ----------------------------------------------------------------- builder
class _ReminderRow(Protocol):
    id: str
    customer_id: str
    status: str
    language: str
    shop_name: str | None
    include_proof_note: bool
    message_text: str
    balance_paisa: int
    oldest_unpaid_date: str
    days_overdue: int
    proof_available: bool
    proof_filename: str | None
    share_link: str | None
    approved_at: datetime | None
    created_at: datetime


def reminder_read(reminder: _ReminderRow, customer_name: str) -> ReminderRead:
    """Single builder used by every endpoint (approve and GET stay identical)."""
    share = ShareObject.model_validate(share_module.build_share_object(reminder))
    approved = reminder.status == "approved"
    return ReminderRead(
        reminder_id=reminder.id,
        customer_id=reminder.customer_id,
        customer_name=customer_name,
        status=reminder.status,  # type: ignore[arg-type]
        language=reminder.language,  # type: ignore[arg-type]
        direction="rtl" if reminder.language == "urdu" else "ltr",
        shop_name=reminder.shop_name,
        include_proof_note=reminder.include_proof_note,
        message_text=reminder.message_text,
        balance_paisa=reminder.balance_paisa,
        oldest_unpaid_date=reminder.oldest_unpaid_date,
        days_overdue=reminder.days_overdue,
        proof_available=reminder.proof_available,
        proof_url=share.proof_url,
        proof_filename=share.proof_filename,
        share_link=share.share_link,
        share=share,
        approved_at=reminder.approved_at if approved else None,
        delivery="manual_share" if approved else None,
        created_at=reminder.created_at,
    )
