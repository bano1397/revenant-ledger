"""AuditRecord ORM model.

Append-only by design: there is intentionally no ``deleted`` column, and no
update or delete routes are exposed for this table (Req 9.3).
Snapshots are JSON strings stored as text.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, String, Text

from app.database import Base


def _new_id() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AuditRecord(Base):
    __tablename__ = "audit_records"

    id = Column(String, primary_key=True, default=_new_id)
    action_type = Column(String, nullable=False)  # e.g. "entry.confirm"
    record_id = Column(String, nullable=False)  # ID of the affected record
    record_type = Column(String, nullable=False)  # "customer" | "entry" | "alias"
    actor = Column(String, nullable=False)  # "shopkeeper" | "system"
    timestamp = Column(DateTime(timezone=True), default=_utcnow)
    snapshot_before = Column(Text, nullable=True)  # JSON string
    snapshot_after = Column(Text, nullable=True)  # JSON string
