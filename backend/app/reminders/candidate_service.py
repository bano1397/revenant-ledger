"""Reminder candidates: customers who owe money and may be reminded (Req 2).

Balances, oldest unpaid dates and days overdue come from the ledger balance
computation. Nothing is cached, so a balance change shows in the next call.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.dependencies import Pagination
from app.reminders.proof import resolve_proof
from app.reminders.repository import ReminderRepository
from app.schemas.page_review import Paginated
from app.schemas.reminder import CandidateRead
from app.services.balance import bulk_balance_views
from app.services.image_store import ImageStore


def list_candidates(
    db: Session, store: ImageStore, today: date, pagination: Pagination
) -> Paginated[CandidateRead]:
    repo = ReminderRepository(db)
    views = [v for v in bulk_balance_views(db, today) if v.summary.balance_paisa > 0]
    settings = repo.settings_by_customer(v.customer.id for v in views)
    views = [
        v
        for v in views
        if not (settings.get(v.customer.id) and settings[v.customer.id].do_not_remind)
    ]
    views.sort(
        key=lambda v: (-v.record.days_overdue, v.customer.name, v.customer.id)
    )
    total = len(views)
    page = views[pagination.offset : pagination.offset + pagination.limit]

    ids = [v.customer.id for v in page]
    drafts = repo.open_draft_ids(ids)
    approved = repo.last_approved_at(ids)

    items: list[CandidateRead] = []
    for v in page:
        cid = v.customer.id
        oldest = v.summary.oldest_unpaid
        row = settings.get(cid)
        items.append(
            CandidateRead(
                customer_id=cid,
                customer_name=v.customer.name,
                balance_paisa=v.summary.balance_paisa,
                oldest_unpaid_date=v.record.oldest_unpaid_date or "",
                days_overdue=v.record.days_overdue,
                has_phone=bool(row and row.phone),
                do_not_remind=False,
                proof_available=(
                    oldest is not None
                    and resolve_proof(db, store, oldest.source) is not None
                ),
                last_approved_at=approved.get(cid),
                open_draft_id=drafts.get(cid),
            )
        )
    return Paginated[CandidateRead](
        items=items, total=total, limit=pagination.limit, offset=pagination.offset
    )
