"""Entry creation and read endpoints (Req 3.1-3.8, 4.6)."""
import re
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.errors import app_error
from app.models.customer import Customer
from app.models.entry import Entry
from app.schemas.entry import EntryCreate, EntryRead, EntryUpdate
from app.schemas.entry_enums import EntryStatusEnum
from app.services.audit_writer import write_audit

router = APIRouter(prefix="/entries", tags=["entries"])

ACTOR = "shopkeeper"
MANUAL_SOURCE = "manual"

# ASCII digits only: ``\d`` would also accept Urdu/Arabic-Indic numerals.
_ISO_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _snapshot(e: Entry) -> dict:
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


def _validate_iso_date(value: str) -> str:
    """Return ``value`` if it is a real YYYY-MM-DD calendar date, else raise 422."""
    if _ISO_DATE_RE.fullmatch(value):
        try:
            date.fromisoformat(value)
            return value
        except ValueError:
            pass
    raise app_error(
        422,
        "INVALID_DATE_FORMAT",
        "Field 'entry_date' must be a real date in YYYY-MM-DD format",
    )


def _get_active_entry(db: Session, entry_id: str) -> Entry:
    entry = db.get(Entry, entry_id)
    if entry is None or entry.deleted:
        raise app_error(404, "ENTRY_NOT_FOUND", "Entry not found")
    return entry


@router.post("", response_model=EntryRead, status_code=201)
def create_entry(body: EntryCreate, db: Session = Depends(get_db)) -> Entry:
    entry_date = _validate_iso_date(body.entry_date)

    customer = db.get(Customer, body.customer_id)
    if customer is None or customer.deleted:
        raise app_error(404, "CUSTOMER_NOT_FOUND", "Customer not found")

    # Photo-sourced entries are always proposed; initial_status is ignored for
    # them (Req 3.2). Only manual entries may start out confirmed (Req 3.4).
    is_manual = body.source == MANUAL_SOURCE
    confirmed = is_manual and body.initial_status == EntryStatusEnum.confirmed
    status = "confirmed" if confirmed else "proposed"

    entry = Entry(
        customer_id=customer.id,
        amount_paisa=body.amount_paisa,
        entry_type=body.entry_type.value,
        entry_date=entry_date,
        source=body.source,
        status=status,
        notes=body.notes,
        confidence_amount=body.confidence_amount.value if body.confidence_amount else None,
        confidence_type=body.confidence_type.value if body.confidence_type else None,
        confidence_date=body.confidence_date.value if body.confidence_date else None,
    )
    db.add(entry)
    try:
        db.flush()  # assigns id/defaults; surfaces constraint violations
        write_audit(
            db,
            "entry.create_confirmed" if confirmed else "entry.create",
            entry.id,
            "entry",
            ACTOR,
            None,
            _snapshot(entry),
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise app_error(422, "VALIDATION_ERROR", "Entry could not be created")
    db.refresh(entry)
    return entry


@router.get("", response_model=list[EntryRead])
def list_entries(
    customer_id: Optional[str] = None,
    status: Optional[EntryStatusEnum] = None,
    db: Session = Depends(get_db),
) -> list[Entry]:
    query = db.query(Entry).filter(Entry.deleted.is_(False))
    if customer_id is not None:
        query = query.filter(Entry.customer_id == customer_id)
    if status is not None:
        query = query.filter(Entry.status == status.value)
    return query.order_by(Entry.entry_date, Entry.created_at, Entry.id).all()


@router.get("/{entry_id}", response_model=EntryRead)
def get_entry(entry_id: str, db: Session = Depends(get_db)) -> Entry:
    return _get_active_entry(db, entry_id)


@router.patch("/{entry_id}", response_model=EntryRead)
def update_entry(
    entry_id: str, body: EntryUpdate, db: Session = Depends(get_db)
) -> Entry:
    """Edit amount_paisa, entry_type, entry_date and notes (Req 6.1-6.3, 6.6)."""
    entry = _get_active_entry(db, entry_id)
    changes = body.model_dump(exclude_unset=True)

    # An explicit null is meaningless for required fields; only notes is clearable.
    for field in ("amount_paisa", "entry_type", "entry_date"):
        if field in changes and changes[field] is None:
            raise app_error(422, "VALIDATION_ERROR", f"Field '{field}' cannot be null")

    if "entry_date" in changes:
        changes["entry_date"] = _validate_iso_date(changes["entry_date"])
    if "entry_type" in changes:
        changes["entry_type"] = changes["entry_type"].value

    before = _snapshot(entry)
    for field, value in changes.items():
        setattr(entry, field, value)

    try:
        db.flush()  # surfaces unique-index / check violations
        write_audit(
            db, "entry.update", entry.id, "entry", ACTOR, before, _snapshot(entry)
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise app_error(
            409,
            "DUPLICATE_ENTRY",
            "Edit would create a duplicate confirmed photo entry",
        )
    db.refresh(entry)
    return entry


def _is_photo_sourced(entry: Entry) -> bool:
    return entry.source.startswith("page:")


def _find_confirmed_duplicate(db: Session, entry: Entry) -> Optional[Entry]:
    """Return another confirmed entry matching the unique-index key, if any.

    Deliberately ignores the ``deleted`` flag: the DB index does too, so this
    names the entry that would actually cause the conflict.
    """
    return (
        db.query(Entry)
        .filter(
            Entry.id != entry.id,
            Entry.status == "confirmed",
            Entry.customer_id == entry.customer_id,
            Entry.amount_paisa == entry.amount_paisa,
            Entry.entry_type == entry.entry_type,
            Entry.entry_date == entry.entry_date,
            Entry.source == entry.source,
        )
        .first()
    )


@router.post("/{entry_id}/confirm", response_model=EntryRead)
def confirm_entry(entry_id: str, db: Session = Depends(get_db)) -> Entry:
    """proposed -> confirmed (Req 4.1-4.5, 5.1-5.3)."""
    entry = _get_active_entry(db, entry_id)
    if entry.status == "confirmed":
        raise app_error(409, "ALREADY_CONFIRMED", "Entry is already confirmed")

    # Duplicate check applies to photo-sourced entries only (Req 5.3).
    if _is_photo_sourced(entry):
        conflict = _find_confirmed_duplicate(db, entry)
        if conflict is not None:
            raise app_error(
                409,
                "DUPLICATE_ENTRY",
                f"Duplicate of confirmed entry {conflict.id}",
            )

    before = _snapshot(entry)
    entry.status = "confirmed"
    try:
        db.flush()  # the unique index is the final guard against races
        write_audit(
            db, "entry.confirm", entry.id, "entry", ACTOR, before, _snapshot(entry)
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise app_error(
            409, "DUPLICATE_ENTRY", "Duplicate of an existing confirmed entry"
        )
    db.refresh(entry)
    return entry


@router.post("/{entry_id}/unconfirm", response_model=EntryRead)
def unconfirm_entry(entry_id: str, db: Session = Depends(get_db)) -> Entry:
    """confirmed photo-sourced -> proposed (Req 13.1-13.5)."""
    entry = _get_active_entry(db, entry_id)
    # State check first: Req 13.2 applies to *confirmed* manual entries, so a
    # proposed entry (manual or not) is ALREADY_PROPOSED (Req 13.3).
    if entry.status == "proposed":
        raise app_error(409, "ALREADY_PROPOSED", "Entry is already proposed")
    if not _is_photo_sourced(entry):
        raise app_error(
            409, "MANUAL_UNCONFIRM", "Manual entries cannot be unconfirmed"
        )

    before = _snapshot(entry)
    entry.status = "proposed"
    write_audit(
        db, "entry.unconfirm", entry.id, "entry", ACTOR, before, _snapshot(entry)
    )
    db.commit()
    db.refresh(entry)
    return entry


@router.delete("/{entry_id}", status_code=204)
def delete_entry(entry_id: str, db: Session = Depends(get_db)) -> Response:
    """Soft-delete an entry (Req 6.4-6.6)."""
    entry = _get_active_entry(db, entry_id)
    before = _snapshot(entry)
    entry.deleted = True
    write_audit(
        db, "entry.delete", entry.id, "entry", ACTOR, before, _snapshot(entry)
    )
    db.commit()
    return Response(status_code=204)
