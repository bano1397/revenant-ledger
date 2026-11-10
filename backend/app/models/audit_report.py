"""AuditReportRow ORM model: the stored audit report of one Page.

All money inside ``payload`` is a JSON integer (paisa). Always reassign
``payload``, never mutate it in place.
"""
from sqlalchemy import (
    JSON,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
)

from app.database import Base
from app.models._ids import new_id


class AuditReportRow(Base):
    __tablename__ = "audit_reports"

    id = Column(String, primary_key=True, default=new_id)
    page_id = Column(String, ForeignKey("pages.id"), nullable=False, unique=True)
    import_batch_id = Column(String, ForeignKey("import_batches.id"), nullable=False)
    revision = Column(Integer, nullable=False, default=1)
    generated_at = Column(DateTime(timezone=True), nullable=False)
    reference_date = Column(String, nullable=True)  # ISO text
    model_used = Column(String, nullable=True)
    # match | mismatch | no_written_total | not_read
    totals_status = Column(String, nullable=False)
    # {"totals": {...}, "suspicious_gaps": [...], "duplicate_lines": [...]}
    payload = Column(JSON, nullable=False)

    __table_args__ = (
        CheckConstraint("revision >= 1", name="ck_audit_report_revision"),
        Index("ix_audit_reports_import", "import_batch_id"),
    )
