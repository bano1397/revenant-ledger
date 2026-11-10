"""Page ORM model: one photographed ledger page.

Money is integer paisa (``BigInteger``). JSON columns are always reassigned,
never mutated in place.
"""
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.orm import relationship

from app.database import Base
from app.models._ids import new_id, utcnow


class Page(Base):
    __tablename__ = "pages"

    id = Column(String, primary_key=True, default=new_id)
    status = Column(String, nullable=False, default="pending_read")
    page_number = Column(Integer, nullable=True)
    year = Column(Integer, nullable=True)
    import_batch_id = Column(String, ForeignKey("import_batches.id"), nullable=True)

    image_key = Column(String, nullable=False)  # "<id>.jpg|png|webp", never client-supplied
    image_format = Column(String, nullable=False)  # jpeg | png | webp
    image_sha256 = Column(String(64), nullable=False)

    schema_name = Column(String, nullable=True)
    model_used = Column(String, nullable=True)
    fallback_used = Column(Boolean, nullable=False, default=False)
    models_tried = Column(JSON, nullable=False, default=list)
    read_attempts = Column(Integer, nullable=False, default=0)
    last_error_code = Column(String, nullable=True)
    reading_started_at = Column(DateTime(timezone=True), nullable=True)
    read_at = Column(DateTime(timezone=True), nullable=True)

    written_total_paisa = Column(BigInteger, nullable=True)
    computed_total_paisa = Column(BigInteger, nullable=True)
    difference_paisa = Column(BigInteger, nullable=True)
    arithmetic_mismatch = Column(Boolean, nullable=True)
    excluded_row_count = Column(Integer, nullable=True)
    warnings = Column(JSON, nullable=False, default=list)

    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    batch = relationship("ImportBatch", back_populates="pages")
    rows = relationship(
        "PageRow", back_populates="page", order_by="PageRow.line_number"
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('queued','reading','pending_read','ready_for_review','reviewed')",
            name="ck_page_status",
        ),
        CheckConstraint("page_number IS NULL OR page_number >= 1", name="ck_page_number"),
        CheckConstraint(
            "year IS NULL OR (year >= 1900 AND year <= 2100)", name="ck_page_year"
        ),
        Index("ix_pages_status", "status"),
        Index("ix_pages_image_sha256", "image_sha256"),  # not unique: allow_duplicate
        Index("ix_pages_import_batch_id", "import_batch_id"),
        Index("ix_pages_created_at", "created_at"),
    )
