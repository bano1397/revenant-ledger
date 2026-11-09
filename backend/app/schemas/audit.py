"""Audit record read schema (Req 9)."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class AuditRecordRead(BaseModel):
    id: str
    action_type: str
    record_id: str
    record_type: str
    actor: str
    timestamp: datetime
    snapshot_before: Optional[str] = None  # JSON string
    snapshot_after: Optional[str] = None  # JSON string

    model_config = {"from_attributes": True}
