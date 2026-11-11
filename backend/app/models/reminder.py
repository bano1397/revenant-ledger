"""Reminder ORM model.

Money is integer paisa. The Customer's phone is never copied here; the
``share_link`` (which contains it) exists only once the Reminder is approved.
"""
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)

from app.database import Base
from app.models._ids import new_id, utcnow


class Reminder(Base):
    __tablename__ = "reminders"

    id = Column(String, primary_key=True, default=new_id)
    customer_id = Column(String, ForeignKey("customers.id"), nullable=False)
    status = Column(String, nullable=False, default="draft")
    language = Column(String, nullable=False)
    shop_name = Column(String, nullable=True)
    include_proof_note = Column(Boolean, nullable=False, default=True)
    message_text = Column(Text, nullable=False)
    # Snapshot taken at drafting time (never recomputed)
    balance_paisa = Column(BigInteger, nullable=False)
    oldest_unpaid_date = Column(String, nullable=False)
    days_overdue = Column(Integer, nullable=False)
    # Proof reference, pinned at drafting time
    oldest_unpaid_entry_id = Column(String, ForeignKey("entries.id"), nullable=False)
    proof_source = Column(String, nullable=False)
    proof_available = Column(Boolean, nullable=False, default=False)
    proof_filename = Column(String, nullable=True)
    share_link = Column(Text, nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','approved','discarded')", name="ck_reminder_status"
        ),
        CheckConstraint(
            "language IN ('urdu','roman_urdu')", name="ck_reminder_language"
        ),
        CheckConstraint("balance_paisa > 0", name="ck_reminder_balance_positive"),
        CheckConstraint("days_overdue >= 0", name="ck_reminder_days_overdue"),
        CheckConstraint(
            "(status = 'approved') = "
            "(share_link IS NOT NULL AND approved_at IS NOT NULL)",
            name="ck_reminder_share_iff_approved",
        ),
        CheckConstraint(
            "(proof_filename IS NOT NULL) = proof_available",
            name="ck_reminder_proof_consistent",
        ),
        Index(
            "uq_reminder_open_draft",
            "customer_id",
            unique=True,
            sqlite_where=text("status = 'draft'"),
            postgresql_where=text("status = 'draft'"),
        ),
        Index("ix_reminders_customer_status", "customer_id", "status"),
        Index("ix_reminders_created_at", "created_at"),
    )
