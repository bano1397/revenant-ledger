"""ImportBatch ORM model. The batch status is derived from its Pages, never stored."""
from sqlalchemy import JSON, Column, DateTime, Integer, String
from sqlalchemy.orm import relationship

from app.database import Base
from app.models._ids import new_id, utcnow


class ImportBatch(Base):
    __tablename__ = "import_batches"

    id = Column(String, primary_key=True, default=new_id)
    year = Column(Integer, nullable=True)
    submitted_count = Column(Integer, nullable=False, default=0)  # files in the request
    # [{position, error_code, page_id}]. Always reassign, never mutate in place.
    rejected_files = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    pages = relationship(
        "Page", back_populates="batch", order_by="Page.page_number"
    )
