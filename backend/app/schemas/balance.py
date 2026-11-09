"""Balance response schema (Req 7)."""
from typing import Optional

from pydantic import BaseModel


class BalanceRecord(BaseModel):
    customer_id: str
    customer_name: str
    balance_paisa: int  # Negative means advance (overpaid)
    is_advance: bool  # True when balance_paisa < 0
    days_overdue: int  # 0 when no unpaid udhaar or balance <= 0
    oldest_unpaid_date: Optional[str] = None  # ISO date, or None

    model_config = {"from_attributes": False}
