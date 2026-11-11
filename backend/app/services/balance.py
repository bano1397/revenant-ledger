"""Balance and FIFO overdue computation (Req 7).

Balance is always derived from confirmed, non-deleted entries and never stored.
All money values are integer paisa.
"""
from dataclasses import dataclass
from datetime import date
from typing import Iterable

from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.entry import Entry
from app.schemas.balance import BalanceRecord


def _sort_key(e: Entry) -> tuple:
    # entry_date ASC, amount DESC, notes ASC (NULLs last), source ASC
    return (e.entry_date, -e.amount_paisa, e.notes is None, e.notes or "", e.source)


@dataclass(frozen=True)
class FifoSummary:
    balance_paisa: int
    oldest_unpaid: Entry | None  # None when balance <= 0


def fifo_summary(entries: Iterable[Entry]) -> FifoSummary:
    """Pure FIFO summary over confirmed, non-deleted entries (caller filters)."""
    entries = list(entries)
    udhaars = sorted((e for e in entries if e.entry_type == "udhaar"), key=_sort_key)
    total_udhaar = sum(int(e.amount_paisa) for e in udhaars)
    total_jama = sum(int(e.amount_paisa) for e in entries if e.entry_type == "jama")
    balance = total_udhaar - total_jama
    if balance <= 0:
        return FifoSummary(balance, None)
    # Apply total jama to udhaars oldest-first; first not fully covered is oldest unpaid.
    remaining = total_jama
    for u in udhaars:
        amount = int(u.amount_paisa)
        if remaining >= amount:
            remaining -= amount
        else:
            return FifoSummary(balance, u)
    return FifoSummary(balance, None)


def record_from_summary(
    customer_id: str, customer_name: str, summary: FifoSummary, today: date
) -> BalanceRecord:
    oldest = summary.oldest_unpaid
    oldest_date = oldest.entry_date if oldest is not None else None
    days = (
        max(0, (today - date.fromisoformat(oldest_date)).days)
        if oldest_date is not None
        else 0
    )
    return BalanceRecord(
        customer_id=customer_id,
        customer_name=customer_name,
        balance_paisa=summary.balance_paisa,
        is_advance=summary.balance_paisa < 0,
        days_overdue=days,
        oldest_unpaid_date=oldest_date,
    )


@dataclass(frozen=True)
class BalanceView:
    customer: Customer
    summary: FifoSummary
    record: BalanceRecord


def _confirmed_entries_query(session: Session):
    return session.query(Entry).filter(
        Entry.status == "confirmed", Entry.deleted.is_(False)
    )


def compute_balance_and_overdue(
    customer_id: str, session: Session, today: date
) -> BalanceRecord:
    entries = (
        _confirmed_entries_query(session).filter(Entry.customer_id == customer_id).all()
    )
    customer = session.get(Customer, customer_id)
    return record_from_summary(
        customer_id,
        customer.name if customer is not None else "",
        fifo_summary(entries),
        today,
    )


def bulk_balance_views(db: Session, today: date) -> list[BalanceView]:
    """Balances for all non-deleted customers using two queries."""
    customers = db.query(Customer).filter(Customer.deleted.is_(False)).all()
    ids = {c.id for c in customers}
    by_customer: dict[str, list[Entry]] = {}
    for e in _confirmed_entries_query(db).all():
        if e.customer_id in ids:
            by_customer.setdefault(e.customer_id, []).append(e)
    views = []
    for c in customers:
        summary = fifo_summary(by_customer.get(c.id, []))
        views.append(
            BalanceView(c, summary, record_from_summary(c.id, c.name, summary, today))
        )
    return views
