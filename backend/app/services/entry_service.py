"""Entry business logic shared by routers and the page-review services.

Functions here flush but never commit; the caller owns the transaction.
"""
import re
from datetime import date
from typing import Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import app_error
from app.models.customer import Customer
from app.models.entry import Entry
from app.services.audit_writer import write_audit

ACTOR = "shopkeeper"
MANUAL_SOURCE = "manual"

# ASCII digits only: ``\d`` would also accept Urdu/Arabic-Indic numerals.
_ISO_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def snapshot(e: Entry) -> dict:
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


def validate_iso_date(value: str) -> str:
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


def is_photo_sourced(entry: Entry) -> bool:
    return entry.source.startswith("page:")


def find_confirmed_duplicate(db: Session, entry: Entry) -> Optional[Entry]:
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


def create_entry_record(
    db: Session,
    *,
    customer: Customer,
    amount_paisa: int,
    entry_type: str,
    entry_date: str,
    source: str,
    notes: Optional[str],
    confidence_amount: Optional[str],
    confidence_type: Optional[str],
    confidence_date: Optional[str],
    initial_status: str,
) -> Entry:
    """Insert an Entry and its audit record. Does not commit.

    Photo-sourced entries are always proposed; ``initial_status`` is ignored
    for them (Req 3.2). Only manual entries may start out confirmed (Req 3.4).
    ``entry_date`` must already be validated. May raise ``IntegrityError``.
    """
    confirmed = source == MANUAL_SOURCE and initial_status == "confirmed"
    entry = Entry(
        customer_id=customer.id,
        amount_paisa=amount_paisa,
        entry_type=entry_type,
        entry_date=entry_date,
        source=source,
        status="confirmed" if confirmed else "proposed",
        notes=notes,
        confidence_amount=confidence_amount,
        confidence_type=confidence_type,
        confidence_date=confidence_date,
    )
    db.add(entry)
    db.flush()  # assigns id/defaults; surfaces constraint violations
    write_audit(
        db,
        "entry.create_confirmed" if confirmed else "entry.create",
        entry.id,
        "entry",
        ACTOR,
        None,
        snapshot(entry),
    )
    return entry


def confirm_entry_record(db: Session, entry: Entry) -> Entry:
    """proposed -> confirmed (Req 4.1-4.5, 5.1-5.3). Does not commit."""
    if entry.status == "confirmed":
        raise app_error(409, "ALREADY_CONFIRMED", "Entry is already confirmed")

    # Duplicate check applies to photo-sourced entries only (Req 5.3).
    if is_photo_sourced(entry):
        conflict = find_confirmed_duplicate(db, entry)
        if conflict is not None:
            raise app_error(
                409,
                "DUPLICATE_ENTRY",
                f"Duplicate of confirmed entry {conflict.id}",
            )

    before = snapshot(entry)
    entry.status = "confirmed"
    try:
        db.flush()  # the unique index is the final guard against races
        write_audit(
            db, "entry.confirm", entry.id, "entry", ACTOR, before, snapshot(entry)
        )
    except IntegrityError:
        raise app_error(
            409, "DUPLICATE_ENTRY", "Duplicate of an existing confirmed entry"
        )
    return entry
