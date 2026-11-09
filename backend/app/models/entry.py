"""Entry ORM model.

Money is stored as integer paisa (``BigInteger`` column, plain ``int`` in Python).

The partial unique index only covers confirmed, photo-sourced entries
(``source LIKE 'page:%'``). Manual entries are intentionally excluded: a
shopkeeper may legitimately record two identical manual sales on the same day.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    String,
    text,
)
from sqlalchemy.orm import relationship

from app.database import Base


def _new_id() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# One shared enum instance so the "confidence_enum" type is declared once.
_confidence_enum = SAEnum("high", "medium", "low", name="confidence_enum")

_PHOTO_CONFIRMED_PREDICATE = "status = 'confirmed' AND source LIKE 'page:%'"


class Entry(Base):
    __tablename__ = "entries"

    id = Column(String, primary_key=True, default=_new_id)
    customer_id = Column(String, ForeignKey("customers.id"), nullable=False)
    amount_paisa = Column(BigInteger, nullable=False)
    entry_type = Column(
        SAEnum("udhaar", "jama", name="entry_type_enum"), nullable=False
    )
    entry_date = Column(String, nullable=False)  # ISO 8601 YYYY-MM-DD text
    source = Column(String, nullable=False)  # "manual" or "page:X:rowY"
    status = Column(
        SAEnum("proposed", "confirmed", name="entry_status_enum"),
        nullable=False,
        default="proposed",
    )
    notes = Column(String, nullable=True)
    deleted = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    # Confidence fields (null for manual entries)
    confidence_amount = Column(_confidence_enum, nullable=True)
    confidence_type = Column(_confidence_enum, nullable=True)
    confidence_date = Column(_confidence_enum, nullable=True)

    customer = relationship("Customer", back_populates="entries")

    __table_args__ = (
        CheckConstraint("amount_paisa > 0", name="ck_entry_amount_positive"),
        Index(
            "uq_confirmed_photo_entry",
            "customer_id",
            "amount_paisa",
            "entry_type",
            "entry_date",
            "source",
            unique=True,
            postgresql_where=text(_PHOTO_CONFIRMED_PREDICATE),
            sqlite_where=text(_PHOTO_CONFIRMED_PREDICATE),
        ),
    )
