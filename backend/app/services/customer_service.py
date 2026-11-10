"""Customer and alias creation shared by the customers router and page-review.

Functions here flush and write audit records but never commit; the caller
owns the transaction.
"""
from sqlalchemy.orm import Session

from app.errors import app_error
from app.models.customer import Customer, CustomerAlias
from app.services.audit_writer import write_audit


def customer_snapshot(c: Customer) -> dict:
    return {
        "id": c.id,
        "name": c.name,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "deleted": bool(c.deleted),
    }


def alias_snapshot(a: CustomerAlias) -> dict:
    return {
        "id": a.id,
        "customer_id": a.customer_id,
        "alias": a.alias,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    }


def create_customer_record(db: Session, name: str, actor: str) -> Customer:
    """Add a Customer and its ``customer.create`` audit record (no commit)."""
    customer = Customer(name=name)
    db.add(customer)
    db.flush()  # assigns id and defaults
    write_audit(
        db, "customer.create", customer.id, "customer", actor, None,
        customer_snapshot(customer),
    )
    return customer


def create_alias_record(
    db: Session, customer: Customer, alias: str, actor: str = "shopkeeper"
) -> CustomerAlias:
    """Add an alias and its ``alias.create`` audit record (no commit)."""
    existing = (
        db.query(CustomerAlias)
        .filter(
            CustomerAlias.customer_id == customer.id,
            CustomerAlias.alias == alias,
        )
        .first()
    )
    if existing is not None:
        raise app_error(
            409, "ALIAS_ALREADY_EXISTS", "Alias already exists for this customer"
        )
    record = CustomerAlias(customer_id=customer.id, alias=alias)
    db.add(record)
    db.flush()
    write_audit(
        db, "alias.create", record.id, "alias", actor, None, alias_snapshot(record)
    )
    return record
