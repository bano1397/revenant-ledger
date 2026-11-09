"""Customer and CustomerAlias ORM models.

``Customer.entries`` refers to ``Entry`` by string name. ``Entry`` is defined in
``app/models/entry.py`` (task 2.2); ``app/models/__init__.py`` (task 2.4) imports
all model modules so the mapper can resolve the reference. Until then, importing
this module alone is fine, but configuring mappers requires ``Entry`` to exist.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, String
from sqlalchemy.orm import relationship

from app.database import Base


def _new_id() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Customer(Base):
    __tablename__ = "customers"

    id = Column(String, primary_key=True, default=_new_id)
    name = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    deleted = Column(Boolean, default=False, nullable=False)

    aliases = relationship(
        "CustomerAlias", back_populates="customer", cascade="all, delete-orphan"
    )
    entries = relationship("Entry", back_populates="customer")


class CustomerAlias(Base):
    __tablename__ = "customer_aliases"

    id = Column(String, primary_key=True, default=_new_id)
    customer_id = Column(String, ForeignKey("customers.id"), nullable=False)
    alias = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    customer = relationship("Customer", back_populates="aliases")
