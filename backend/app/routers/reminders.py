"""Reminders API.

This module currently holds the proof endpoint. Other reminder routes are
added by later tasks; fixed paths such as ``/reminders/candidates`` and
``/reminders/drafts`` must be declared before ``/reminders/{reminder_id}``.
"""
from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from PIL import UnidentifiedImageError
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import Pagination, get_image_store, get_pagination, get_today
from app.models.reminder import Reminder
from app.models.customer import Customer
from app.reminders import reminder_service
from app.reminders.candidate_service import list_candidates
from app.reminders.proof import render_proof_png, resolve_proof
from app.reminders.slug import content_disposition
from app.schemas.page_review import Paginated
from app.schemas.reminder import (
    CandidateRead,
    DraftBody,
    EditBody,
    ReminderRead,
    reminder_read,
)
from app.services.image_store import ImageNotFoundError, ImageStore
from app.services.messages import ErrorCode, page_error

router = APIRouter(prefix="/reminders", tags=["reminders"])

_PROOF_HEADERS = {
    "Cache-Control": "private, no-store",
    "X-Content-Type-Options": "nosniff",
}


def _name(db: Session, customer_id: str) -> str:
    customer = db.get(Customer, customer_id)
    return customer.name if customer is not None else ""


# Fixed paths such as /candidates must stay above /{reminder_id} routes.
@router.get("/candidates", response_model=Paginated[CandidateRead])
def get_candidates(
    db: Annotated[Session, Depends(get_db)],
    store: Annotated[ImageStore, Depends(get_image_store)],
    today: Annotated[date, Depends(get_today)],
    pagination: Annotated[Pagination, Depends(get_pagination)],
) -> Paginated[CandidateRead]:
    """List customers who owe money, oldest debts first."""
    return list_candidates(db, store, today, pagination)


@router.post("/drafts", response_model=ReminderRead, status_code=201)
def post_draft(
    body: DraftBody,
    db: Annotated[Session, Depends(get_db)],
    store: Annotated[ImageStore, Depends(get_image_store)],
    today: Annotated[date, Depends(get_today)],
) -> ReminderRead:
    """Draft a reminder for a customer who owes money."""
    reminder = reminder_service.draft(db, store, today, body)
    return reminder_read(reminder, _name(db, reminder.customer_id))


@router.get("", response_model=Paginated[ReminderRead])
def get_reminders(
    db: Annotated[Session, Depends(get_db)],
    pagination: Annotated[Pagination, Depends(get_pagination)],
    status: Annotated[str | None, Query()] = None,
    customer_id: Annotated[str | None, Query()] = None,
) -> Paginated[ReminderRead]:
    """List reminders, newest first."""
    return reminder_service.list_reminders(db, status, customer_id, pagination)


@router.get("/{reminder_id}", response_model=ReminderRead)
def get_reminder(
    reminder_id: str, db: Annotated[Session, Depends(get_db)]
) -> ReminderRead:
    """One reminder with its Share_Object."""
    return reminder_service.get(db, reminder_id)


@router.patch("/{reminder_id}", response_model=ReminderRead)
def patch_reminder(
    reminder_id: str,
    body: EditBody,
    db: Annotated[Session, Depends(get_db)],
) -> ReminderRead:
    """Replace the message text of a draft."""
    reminder = reminder_service.edit(db, reminder_id, body)
    return reminder_read(reminder, _name(db, reminder.customer_id))


@router.post("/{reminder_id}/discard", response_model=ReminderRead)
def post_discard(
    reminder_id: str, db: Annotated[Session, Depends(get_db)]
) -> ReminderRead:
    """Discard a draft."""
    reminder = reminder_service.discard(db, reminder_id)
    return reminder_read(reminder, _name(db, reminder.customer_id))


@router.post("/{reminder_id}/approve", response_model=ReminderRead)
def post_approve(
    reminder_id: str,
    db: Annotated[Session, Depends(get_db)],
    today: Annotated[date, Depends(get_today)],
) -> ReminderRead:
    """Approve one draft and return its Share_Link and Share_Object."""
    reminder = reminder_service.approve(db, today, reminder_id)
    return reminder_read(reminder, _name(db, reminder.customer_id))


@router.get("/{reminder_id}/proof")
def get_proof(
    reminder_id: str,
    db: Annotated[Session, Depends(get_db)],
    store: Annotated[ImageStore, Depends(get_image_store)],
    download: Annotated[bool, Query()] = False,
) -> Response:
    """Serve the pinned proof Crop of a Reminder as a PNG."""
    reminder = db.get(Reminder, reminder_id)
    if reminder is None:
        raise page_error(404, ErrorCode.REMINDER_NOT_FOUND)

    # Resolve from the source pinned at drafting time, never the current ledger.
    ref = resolve_proof(db, store, reminder.proof_source)
    filename = reminder.proof_filename
    if ref is None or filename is None:
        raise page_error(404, ErrorCode.PROOF_NOT_AVAILABLE)
    try:
        png = render_proof_png(store, ref)
    except (ImageNotFoundError, UnidentifiedImageError, OSError):
        raise page_error(404, ErrorCode.PROOF_NOT_AVAILABLE) from None

    disposition = content_disposition(
        "attachment" if download else "inline", filename
    )
    return Response(
        content=png,
        media_type="image/png",
        headers={**_PROOF_HEADERS, "Content-Disposition": disposition},
    )
