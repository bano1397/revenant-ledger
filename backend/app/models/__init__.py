"""Import every model module so Base.metadata sees all tables."""
from app.models.audit import AuditRecord
from app.models.audit_report import AuditReportRow
from app.models.customer import Customer, CustomerAlias
from app.models.entry import Entry
from app.models.import_batch import ImportBatch
from app.models.page import Page
from app.models.page_row import PageRow

__all__ = [
    "AuditRecord",
    "AuditReportRow",
    "Customer",
    "CustomerAlias",
    "Entry",
    "ImportBatch",
    "Page",
    "PageRow",
]
