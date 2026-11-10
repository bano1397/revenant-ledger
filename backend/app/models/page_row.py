"""PageRow ORM model: one ledger line read from a Page.

Each of the five fields has six columns: ``<field>_ai`` (as read, never
changed), ``_current`` (what the shopkeeper sees), ``_confidence``,
``_unclear``, ``_raw`` and ``_edited``. Money is ``amount_paisa_*`` in integer
paisa.
"""
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.database import Base
from app.models._ids import new_id, utcnow


class PageRow(Base):
    __tablename__ = "page_rows"

    id = Column(String, primary_key=True, default=new_id)
    page_id = Column(String, ForeignKey("pages.id"), nullable=False)
    line_number = Column(Integer, nullable=False)
    status = Column(String, nullable=False, default="proposed")

    # date (ISO text)
    date_ai = Column(String, nullable=True)
    date_current = Column(String, nullable=True)
    date_confidence = Column(String, nullable=False)
    date_unclear = Column(Boolean, nullable=False)
    date_raw = Column(String, nullable=True)
    date_edited = Column(Boolean, nullable=False, default=False)
    # customer (free text as written)
    customer_ai = Column(String, nullable=True)
    customer_current = Column(String, nullable=True)
    customer_confidence = Column(String, nullable=False)
    customer_unclear = Column(Boolean, nullable=False)
    customer_raw = Column(String, nullable=True)
    customer_edited = Column(Boolean, nullable=False, default=False)
    # item
    item_ai = Column(String, nullable=True)
    item_current = Column(String, nullable=True)
    item_confidence = Column(String, nullable=False)
    item_unclear = Column(Boolean, nullable=False)
    item_raw = Column(String, nullable=True)
    item_edited = Column(Boolean, nullable=False, default=False)
    # amount (integer paisa)
    amount_paisa_ai = Column(BigInteger, nullable=True)
    amount_paisa_current = Column(BigInteger, nullable=True)
    amount_paisa_confidence = Column(String, nullable=False)
    amount_paisa_unclear = Column(Boolean, nullable=False)
    amount_paisa_raw = Column(String, nullable=True)
    amount_paisa_edited = Column(Boolean, nullable=False, default=False)
    # type (udhaar | jama)
    type_ai = Column(String, nullable=True)
    type_current = Column(String, nullable=True)
    type_confidence = Column(String, nullable=False)
    type_unclear = Column(Boolean, nullable=False)
    type_raw = Column(String, nullable=True)
    type_edited = Column(Boolean, nullable=False, default=False)

    bbox_x_min = Column(Float, nullable=False)
    bbox_y_min = Column(Float, nullable=False)
    bbox_x_max = Column(Float, nullable=False)
    bbox_y_max = Column(Float, nullable=False)
    warnings = Column(JSON, nullable=False, default=list)

    customer_id = Column(String, ForeignKey("customers.id"), nullable=True)
    link_status = Column(String, nullable=False, default="unresolved")
    entry_id = Column(String, ForeignKey("entries.id"), nullable=True)

    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    page = relationship("Page", back_populates="rows")

    __table_args__ = (
        UniqueConstraint("page_id", "line_number", name="uq_page_row_line"),
        UniqueConstraint("entry_id", name="uq_page_row_entry"),
        CheckConstraint(
            "status IN ('proposed','confirmed','rejected')", name="ck_page_row_status"
        ),
        CheckConstraint(
            "link_status IN ('unresolved','auto_exact','shopkeeper')",
            name="ck_page_row_link",
        ),
        CheckConstraint("line_number >= 1", name="ck_page_row_line"),
        CheckConstraint(
            "amount_paisa_current IS NULL OR amount_paisa_current >= 0",
            name="ck_page_row_amount",
        ),
        CheckConstraint(
            "date_confidence IN ('high','medium','low') "
            "AND customer_confidence IN ('high','medium','low') "
            "AND item_confidence IN ('high','medium','low') "
            "AND amount_paisa_confidence IN ('high','medium','low') "
            "AND type_confidence IN ('high','medium','low')",
            name="ck_page_row_confidence",
        ),
        Index("ix_page_rows_page_status", "page_id", "status"),
        Index("ix_page_rows_customer_id", "customer_id"),
    )
