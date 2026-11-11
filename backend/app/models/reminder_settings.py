"""ReminderSettings ORM model: per-Customer do-not-remind flag and phone."""
from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, ForeignKey, String

from app.database import Base
from app.models._ids import utcnow


class ReminderSettings(Base):
    __tablename__ = "reminder_settings"

    customer_id = Column(String, ForeignKey("customers.id"), primary_key=True)
    do_not_remind = Column(Boolean, nullable=False, default=False)
    phone = Column(String, nullable=True)  # Normalised_Phone, digits only
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "phone IS NULL OR (length(phone) BETWEEN 8 AND 15 "
            "AND substr(phone, 1, 1) <> '0')",
            name="ck_reminder_settings_phone",
        ),
    )
