"""Read-only audit trail endpoints (Req 9.3, 9.6).

Only GET routes exist; audit records are append-only and can never be
changed or removed through the API.

Soft-deleted entries/customers still exist in the DB, and their trail
(including the delete / merge records) must stay viewable, so we only
return 404 when the row does not exist at all.

Customer trails include merge-related actions recorded against the customer
id (``customer.delete`` on the source and ``customer.merge_target`` on the
target). Per-entry ``entry.reassign`` and ``alias.reassign`` records are
recorded against the entry/alias ids and appear in those trails instead.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.errors import app_error
from app.models.audit import AuditRecord
from app.models.customer import Customer
from app.models.entry import Entry
from app.schemas.audit import AuditRecordRead

router = APIRouter(tags=["audit"])


def _trail(db: Session, record_type: str, record_id: str) -> list[AuditRecord]:
    # Timestamp ASC, id as a deterministic tiebreak for equal timestamps.
    return (
        db.query(AuditRecord)
        .filter(
            AuditRecord.record_type == record_type,
            AuditRecord.record_id == record_id,
        )
        .order_by(AuditRecord.timestamp.asc(), AuditRecord.id.asc())
        .all()
    )


@router.get("/entries/{entry_id}/audit", response_model=list[AuditRecordRead])
def get_entry_audit(entry_id: str, db: Session = Depends(get_db)) -> list[AuditRecord]:
    if db.get(Entry, entry_id) is None:
        raise app_error(404, "ENTRY_NOT_FOUND", "Entry not found")
    return _trail(db, "entry", entry_id)


@router.get("/customers/{customer_id}/audit", response_model=list[AuditRecordRead])
def get_customer_audit(
    customer_id: str, db: Session = Depends(get_db)
) -> list[AuditRecord]:
    if db.get(Customer, customer_id) is None:
        raise app_error(404, "CUSTOMER_NOT_FOUND", "Customer not found")
    return _trail(db, "customer", customer_id)
