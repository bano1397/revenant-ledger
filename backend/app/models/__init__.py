"""Import every model module so Base.metadata sees all tables."""
from app.models.audit import AuditRecord
from app.models.customer import Customer, CustomerAlias
from app.models.entry import Entry

__all__ = ["AuditRecord", "Customer", "CustomerAlias", "Entry"]
