"""Balance and FIFO overdue computation (Req 7).

Balance is always derived from confirmed, non-deleted entries and never stored.
All money values are integer paisa.
"""
from datetime import date

from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.entry import Entry
from app.schemas.balance import BalanceRecord


def _sort_key(e: Entry) -> tuple:
    # entry_date ASC, amount DESC, notes ASC (NULLs last), source ASC
    return (e.entry_date, -e.amount_paisa, e.notes is None, e.notes or "", e.source)


def compute_balance_and_overdue(
    customer_id: str, session: Session, today: date
) -> BalanceRecord:
    entries = (
        session.query(Entry)
        .filter(
            Entry.customer_id == customer_id,
            Entry.status == "confirmed",
            Entry.deleted.is_(False),
        )
        .all()
    )

    udhaars = sorted((e for e in entries if e.entry_type == "udhaar"), key=_sort_key)
    jamas = [e for e in entries if e.entry_type == "jama"]

    total_udhaar = sum(int(e.amount_paisa) for e in udhaars)
    total_jama = sum(int(e.amount_paisa) for e in jamas)
    balance = total_udhaar - total_jama

    # FIFO: apply total jama to udhaars oldest-first; first one not fully covered
    # is the oldest unpaid.
    remaining = total_jama
    oldest_unpaid_date = None
    for u in udhaars:
        amount = int(u.amount_paisa)
        if remaining >= amount:
            remaining -= amount
        else:
            oldest_unpaid_date = u.entry_date
            break

    if balance <= 0 or oldest_unpaid_date is None:
        days_overdue = 0
        oldest_unpaid_date = None if balance <= 0 else oldest_unpaid_date
    else:
        days_overdue = max(0, (today - date.fromisoformat(oldest_unpaid_date)).days)

    customer = session.get(Customer, customer_id)
    return BalanceRecord(
        customer_id=customer_id,
        customer_name=customer.name if customer is not None else "",
        balance_paisa=balance,
        is_advance=balance < 0,
        days_overdue=days_overdue,
        oldest_unpaid_date=oldest_unpaid_date,
    )
