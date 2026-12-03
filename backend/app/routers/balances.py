"""Balance endpoints (Req 7.1-7.7).

Balances are always derived from confirmed entries; nothing is stored.
"""
from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_today
from app.errors import app_error
from app.models.customer import Customer
from app.schemas.balance import BalanceRecord
from app.services.balance import compute_balance_and_overdue

router = APIRouter(prefix="/balances", tags=["balances"])


@router.get("", response_model=list[BalanceRecord])
def list_balances(
    db: Session = Depends(get_db), today: date = Depends(get_today)
) -> list[BalanceRecord]:
    """All non-deleted customers, most overdue first.

    Ties (including every customer with days_overdue 0, advance ones too)
    are ordered by customer name, then id, so the order is deterministic.
    """
    customers = db.query(Customer).filter(Customer.deleted.is_(False)).all()
    records = [compute_balance_and_overdue(c.id, db, today) for c in customers]
    records.sort(key=lambda r: (-r.days_overdue, r.customer_name, r.customer_id))
    return records


@router.get("/{customer_id}", response_model=BalanceRecord)
def get_balance(
    customer_id: str, db: Session = Depends(get_db), today: date = Depends(get_today)
) -> BalanceRecord:
    customer = db.get(Customer, customer_id)
    if customer is None or customer.deleted:
        raise app_error(404, "CUSTOMER_NOT_FOUND", "Customer not found")
    return compute_balance_and_overdue(customer.id, db, today)
