"""Monthly summary endpoint (Req 8.1-8.6).

All values are derived from confirmed, non-deleted entries using integer sums.
"""
import re
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.errors import app_error
from app.models.customer import Customer
from app.models.entry import Entry
from app.schemas.summary import MonthlySummary

router = APIRouter(prefix="/summary", tags=["summary"])

_ASCII_INT = re.compile(r"[0-9]{1,4}")


def _parse_year_month(year: Optional[str], month: Optional[str]) -> tuple[int, int]:
    """Parse year/month; any missing or malformed value -> 422 INVALID_MONTH_FORMAT."""
    if (
        year is None
        or month is None
        or not _ASCII_INT.fullmatch(year)
        or not _ASCII_INT.fullmatch(month)
    ):
        raise app_error(
            422, "INVALID_MONTH_FORMAT", "year and month must be integers (month 1-12)"
        )
    y, m = int(year), int(month)
    if not (1 <= y <= 9999) or not (1 <= m <= 12):
        raise app_error(
            422, "INVALID_MONTH_FORMAT", "year must be 1-9999 and month must be 1-12"
        )
    return y, m


def _sum_paisa(db: Session, base_filters: list, entry_type: str, *date_filters) -> int:
    total = (
        db.query(func.coalesce(func.sum(Entry.amount_paisa), 0))
        .filter(*base_filters, Entry.entry_type == entry_type, *date_filters)
        .scalar()
    )
    return int(total or 0)


@router.get("", response_model=MonthlySummary)
def monthly_summary(
    year: Optional[str] = Query(default=None),
    month: Optional[str] = Query(default=None),
    customer_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> MonthlySummary:
    y, m = _parse_year_month(year, month)

    if customer_id is not None:
        customer = db.get(Customer, customer_id)
        if customer is None or customer.deleted:
            raise app_error(404, "CUSTOMER_NOT_FOUND", "Customer not found")

    month_start = f"{y:04d}-{m:02d}-01"
    next_start = f"{y + 1:04d}-01-01" if m == 12 else f"{y:04d}-{m + 1:02d}-01"

    filters = [Entry.status == "confirmed", Entry.deleted.is_(False)]
    if customer_id is not None:
        filters.append(Entry.customer_id == customer_id)

    in_month = (Entry.entry_date >= month_start, Entry.entry_date < next_start)
    to_month_end = (Entry.entry_date < next_start,)

    udhaar = _sum_paisa(db, filters, "udhaar", *in_month)
    jama = _sum_paisa(db, filters, "jama", *in_month)
    outstanding = _sum_paisa(db, filters, "udhaar", *to_month_end) - _sum_paisa(
        db, filters, "jama", *to_month_end
    )

    return MonthlySummary(
        year=y,
        month=m,
        customer_id=customer_id,
        udhaar_total_paisa=udhaar,
        jama_total_paisa=jama,
        net_change_paisa=udhaar - jama,
        total_outstanding_paisa=outstanding,
    )
