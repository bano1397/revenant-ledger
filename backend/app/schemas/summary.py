"""Monthly summary response schema (Req 8)."""
from typing import Optional

from pydantic import BaseModel


class MonthlySummary(BaseModel):
    year: int
    month: int  # 1-12
    customer_id: Optional[str] = None  # None = all customers
    udhaar_total_paisa: int
    jama_total_paisa: int
    net_change_paisa: int  # udhaar_total - jama_total
    total_outstanding_paisa: int  # cumulative balance up to end of month
