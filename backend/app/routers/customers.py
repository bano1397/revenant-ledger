"""Customer CRUD endpoints (Req 1.1-1.9)."""
from datetime import date

from fastapi import APIRouter, Depends, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.errors import app_error
from app.models.customer import Customer, CustomerAlias
from app.models.entry import Entry
from app.schemas.customer import (
    AliasCreate,
    AliasRead,
    CustomerCreate,
    CustomerRead,
    CustomerUpdate,
    MergeRequest,
)
from app.services.audit_writer import write_audit
from app.services.balance import compute_balance_and_overdue

router = APIRouter(prefix="/customers", tags=["customers"])

ACTOR = "shopkeeper"


def _snapshot(c: Customer) -> dict:
    return {
        "id": c.id,
        "name": c.name,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "deleted": bool(c.deleted),
    }


def _get_active_customer(db: Session, customer_id: str) -> Customer:
    customer = db.get(Customer, customer_id)
    if customer is None or customer.deleted:
        raise app_error(404, "CUSTOMER_NOT_FOUND", "Customer not found")
    return customer


@router.post("", response_model=CustomerRead, status_code=201)
def create_customer(body: CustomerCreate, db: Session = Depends(get_db)) -> Customer:
    customer = Customer(name=body.name)
    db.add(customer)
    db.flush()  # assigns id and defaults
    write_audit(
        db, "customer.create", customer.id, "customer", ACTOR, None, _snapshot(customer)
    )
    db.commit()
    db.refresh(customer)
    return customer


@router.get("", response_model=list[CustomerRead])
def list_customers(db: Session = Depends(get_db)) -> list[Customer]:
    return (
        db.query(Customer)
        .filter(Customer.deleted.is_(False))
        .order_by(Customer.created_at, Customer.id)
        .all()
    )


@router.get("/{customer_id}", response_model=CustomerRead)
def get_customer(customer_id: str, db: Session = Depends(get_db)) -> Customer:
    return _get_active_customer(db, customer_id)


@router.patch("/{customer_id}", response_model=CustomerRead)
def update_customer(
    customer_id: str, body: CustomerUpdate, db: Session = Depends(get_db)
) -> Customer:
    customer = _get_active_customer(db, customer_id)
    before = _snapshot(customer)
    customer.name = body.name
    db.flush()
    write_audit(
        db, "customer.update", customer.id, "customer", ACTOR, before, _snapshot(customer)
    )
    db.commit()
    db.refresh(customer)
    return customer


@router.delete("/{customer_id}", status_code=204)
def delete_customer(
    customer_id: str, force: bool = False, db: Session = Depends(get_db)
) -> Response:
    customer = _get_active_customer(db, customer_id)
    balance = compute_balance_and_overdue(customer.id, db, date.today()).balance_paisa
    if balance != 0 and not force:
        raise app_error(
            409,
            "NON_ZERO_BALANCE",
            f"Customer has a non-zero balance of {balance} paisa; "
            "use force=true to delete anyway",
        )
    before = _snapshot(customer)
    customer.deleted = True
    db.flush()
    write_audit(
        db, "customer.delete", customer.id, "customer", ACTOR, before, _snapshot(customer)
    )
    db.commit()
    return Response(status_code=204)


# --- Aliases (Req 2.1, 2.2) -------------------------------------------------


def _alias_snapshot(a: CustomerAlias) -> dict:
    return {
        "id": a.id,
        "customer_id": a.customer_id,
        "alias": a.alias,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    }


@router.post("/{customer_id}/aliases", response_model=AliasRead, status_code=201)
def create_alias(
    customer_id: str, body: AliasCreate, db: Session = Depends(get_db)
) -> CustomerAlias:
    customer = _get_active_customer(db, customer_id)
    existing = (
        db.query(CustomerAlias)
        .filter(
            CustomerAlias.customer_id == customer.id,
            CustomerAlias.alias == body.alias,
        )
        .first()
    )
    if existing is not None:
        raise app_error(
            409, "ALIAS_ALREADY_EXISTS", "Alias already exists for this customer"
        )
    alias = CustomerAlias(customer_id=customer.id, alias=body.alias)
    db.add(alias)
    db.flush()
    write_audit(
        db, "alias.create", alias.id, "alias", ACTOR, None, _alias_snapshot(alias)
    )
    db.commit()
    db.refresh(alias)
    return alias


@router.get("/{customer_id}/aliases", response_model=list[AliasRead])
def list_aliases(customer_id: str, db: Session = Depends(get_db)) -> list[CustomerAlias]:
    customer = _get_active_customer(db, customer_id)
    return (
        db.query(CustomerAlias)
        .filter(CustomerAlias.customer_id == customer.id)
        .order_by(CustomerAlias.created_at, CustomerAlias.id)
        .all()
    )


@router.delete("/{customer_id}/aliases/{alias_id}", status_code=204)
def delete_alias(
    customer_id: str, alias_id: str, db: Session = Depends(get_db)
) -> Response:
    customer = _get_active_customer(db, customer_id)
    alias = db.get(CustomerAlias, alias_id)
    if alias is None or alias.customer_id != customer.id:
        raise app_error(404, "ALIAS_NOT_FOUND", "Alias not found")
    before = _alias_snapshot(alias)
    db.delete(alias)
    write_audit(db, "alias.delete", alias_id, "alias", ACTOR, before, None)
    db.commit()
    return Response(status_code=204)


# --- Merge (Req 2.3, 2.4) ---------------------------------------------------

SYSTEM_ACTOR = "system"


def _entry_snapshot(e: Entry) -> dict:
    return {
        "id": e.id,
        "customer_id": e.customer_id,
        "amount_paisa": e.amount_paisa,
        "entry_type": e.entry_type,
        "entry_date": e.entry_date,
        "source": e.source,
        "status": e.status,
        "notes": e.notes,
        "deleted": bool(e.deleted),
    }


@router.post("/{customer_id}/merge", response_model=CustomerRead)
def merge_customer(
    customer_id: str, body: MergeRequest, db: Session = Depends(get_db)
) -> Customer:
    """Merge the path customer (source) into ``body.target_customer_id``.

    ``body.source_customer_id`` must match the path id. Everything happens in
    one transaction; balances are derived from entries, so the target's
    balance afterwards is simply the sum of its (now larger) entry set.
    """
    if body.source_customer_id != customer_id:
        raise app_error(
            400,
            "MERGE_SOURCE_MISMATCH",
            "source_customer_id must match the customer id in the path",
        )
    if body.target_customer_id == customer_id:
        raise app_error(400, "SELF_MERGE", "Cannot merge a customer into itself")

    source = _get_active_customer(db, customer_id)
    target = _get_active_customer(db, body.target_customer_id)

    target_before = _snapshot(target)
    source_before = _snapshot(source)

    entries = (
        db.query(Entry)
        .filter(Entry.customer_id == source.id, Entry.deleted.is_(False))
        .order_by(Entry.created_at, Entry.id)
        .all()
    )
    for entry in entries:
        before = _entry_snapshot(entry)
        entry.customer_id = target.id
        write_audit(
            db, "entry.reassign", entry.id, "entry", SYSTEM_ACTOR,
            before, _entry_snapshot(entry),
        )
    try:
        # Surface unique-index violations (duplicate confirmed photo entry) here
        # rather than at a later autoflush outside the guarded block.
        db.flush()
    except IntegrityError:
        db.rollback()
        raise app_error(
            409,
            "DUPLICATE_ENTRY",
            "Merge would create a duplicate confirmed photo entry on the target",
        )

    target_aliases = {
        a.alias
        for a in db.query(CustomerAlias).filter(CustomerAlias.customer_id == target.id)
    }
    aliases = (
        db.query(CustomerAlias)
        .filter(CustomerAlias.customer_id == source.id)
        .order_by(CustomerAlias.created_at, CustomerAlias.id)
        .all()
    )
    for alias in aliases:
        before = _alias_snapshot(alias)
        if alias.alias in target_aliases:
            # Target already has this alias: drop the duplicate (after=None).
            db.delete(alias)
            write_audit(
                db, "alias.reassign", alias.id, "alias", SYSTEM_ACTOR, before, None
            )
            continue
        alias.customer_id = target.id
        target_aliases.add(alias.alias)
        write_audit(
            db, "alias.reassign", alias.id, "alias", SYSTEM_ACTOR,
            before, _alias_snapshot(alias),
        )

    source.deleted = True
    write_audit(
        db, "customer.delete", source.id, "customer", SYSTEM_ACTOR,
        source_before, _snapshot(source),
    )
    target_after = {
        **_snapshot(target),
        "merged_from": source.id,
        "entries_reassigned": len(entries),
        "aliases_processed": len(aliases),
    }
    write_audit(
        db, "customer.merge_target", target.id, "customer", SYSTEM_ACTOR,
        target_before, target_after,
    )

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise app_error(
            409,
            "DUPLICATE_ENTRY",
            "Merge would create a duplicate confirmed photo entry on the target",
        )
    db.refresh(target)
    return target
