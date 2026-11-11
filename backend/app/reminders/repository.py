"""All reminder SQL lives here so the services stay readable.

The repository never commits: the calling service owns the transaction.
"""
from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import Reminder, ReminderSettings


class ReminderRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    # --- settings -------------------------------------------------------
    def get_settings(self, customer_id: str) -> ReminderSettings | None:
        return self.db.get(ReminderSettings, customer_id)

    def upsert_settings(
        self, customer_id: str, do_not_remind: bool, phone: str | None
    ) -> ReminderSettings:
        row = self.get_settings(customer_id)
        if row is None:
            row = ReminderSettings(
                customer_id=customer_id, do_not_remind=do_not_remind, phone=phone
            )
            self.db.add(row)
        else:
            row.do_not_remind = do_not_remind
            row.phone = phone
        self.db.flush()
        return row

    def settings_by_customer(
        self, customer_ids: Iterable[str]
    ) -> dict[str, ReminderSettings]:
        ids = list(customer_ids)
        if not ids:
            return {}
        rows = self.db.scalars(
            select(ReminderSettings).where(ReminderSettings.customer_id.in_(ids))
        ).all()
        return {r.customer_id: r for r in rows}

    # --- reminders ------------------------------------------------------
    def get(self, reminder_id: str) -> Reminder | None:
        return self.db.get(Reminder, reminder_id)

    def open_draft_for(self, customer_id: str) -> Reminder | None:
        return self.db.scalars(
            select(Reminder).where(
                Reminder.customer_id == customer_id, Reminder.status == "draft"
            )
        ).first()

    def open_drafts_for(self, customer_id: str) -> list[Reminder]:
        return list(
            self.db.scalars(
                select(Reminder)
                .where(Reminder.customer_id == customer_id, Reminder.status == "draft")
                .order_by(Reminder.created_at, Reminder.id)
            ).all()
        )

    def open_draft_ids(self, customer_ids: Iterable[str]) -> dict[str, str]:
        ids = list(customer_ids)
        if not ids:
            return {}
        rows = self.db.execute(
            select(Reminder.customer_id, Reminder.id).where(
                Reminder.customer_id.in_(ids), Reminder.status == "draft"
            )
        ).all()
        return {cid: rid for cid, rid in rows}

    def last_approved_at(self, customer_ids: Iterable[str]) -> dict[str, datetime]:
        ids = list(customer_ids)
        if not ids:
            return {}
        rows = self.db.execute(
            select(Reminder.customer_id, func.max(Reminder.approved_at))
            .where(Reminder.customer_id.in_(ids), Reminder.status == "approved")
            .group_by(Reminder.customer_id)
        ).all()
        return {cid: ts for cid, ts in rows if ts is not None}

    def list(
        self,
        status: str | None,
        customer_id: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Reminder], int]:
        conditions = []
        if status is not None:
            conditions.append(Reminder.status == status)
        if customer_id is not None:
            conditions.append(Reminder.customer_id == customer_id)
        total = self.db.scalar(
            select(func.count()).select_from(Reminder).where(*conditions)
        ) or 0
        items = self.db.scalars(
            select(Reminder)
            .where(*conditions)
            .order_by(Reminder.created_at.desc(), Reminder.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        return list(items), total

    def approve_if_draft(
        self, reminder_id: str, approved_at: datetime, share_link: str
    ) -> bool:
        """Conditional UPDATE; True only for the one request that wins."""
        result = self.db.execute(
            update(Reminder)
            .where(Reminder.id == reminder_id, Reminder.status == "draft")
            .values(status="approved", approved_at=approved_at, share_link=share_link)
            .execution_options(synchronize_session=False)
        )
        self.db.flush()
        # Make any already-loaded instance reflect the new row state.
        if result.rowcount == 1:
            loaded = self.db.get(Reminder, reminder_id)
            if loaded is not None:
                self.db.refresh(loaded)
        return result.rowcount == 1
