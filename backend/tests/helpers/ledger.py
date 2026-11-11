"""Build ledgers from drawn specs and compute the independent balance oracle."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from sqlalchemy.orm import Session

from app.models.customer import Customer, CustomerAlias
from app.models.entry import Entry
from app.models.reminder_settings import ReminderSettings


@dataclass(frozen=True)
class CustomerSpec:
    name: str
    aliases: tuple[str, ...] = ()
    deleted: bool = False
    do_not_remind: bool = False
    phone: str | None = None  # already a Normalised_Phone
    has_settings: bool = False


@dataclass(frozen=True)
class EntrySpec:
    customer_index: int
    amount_paisa: int
    entry_type: str  # udhaar | jama
    entry_date: str  # ISO 8601
    status: str = "confirmed"  # confirmed | proposed
    deleted: bool = False
    source: str = "manual"
    notes: str | None = None


@dataclass(frozen=True)
class LedgerSpec:
    customers: tuple[CustomerSpec, ...] = ()
    entries: tuple[EntrySpec, ...] = field(default_factory=tuple)


def build_ledger(session: Session, spec: LedgerSpec) -> list[str]:
    """Insert the spec and return the Customer ids in spec order.

    Entries whose ``customer_index`` is out of range are skipped.
    """
    ids: list[str] = []
    for c in spec.customers:
        customer = Customer(name=c.name, deleted=c.deleted)
        customer.aliases = [CustomerAlias(alias=a) for a in c.aliases]
        session.add(customer)
        session.flush()
        ids.append(customer.id)
        if c.has_settings or c.do_not_remind or c.phone is not None:
            session.add(
                ReminderSettings(
                    customer_id=customer.id, do_not_remind=c.do_not_remind, phone=c.phone
                )
            )
    for e in spec.entries:
        if not 0 <= e.customer_index < len(ids):
            continue
        session.add(
            Entry(
                customer_id=ids[e.customer_index],
                amount_paisa=e.amount_paisa,
                entry_type=e.entry_type,
                entry_date=e.entry_date,
                status=e.status,
                deleted=e.deleted,
                source=e.source,
                notes=e.notes,
            )
        )
    session.commit()
    return ids


def independent_balance(entries: Iterable[Entry | EntrySpec]) -> int:
    """Confirmed, non-deleted Udhaar minus Jama, summed with no ledger code."""
    total = 0
    for e in entries:
        if e.status != "confirmed" or e.deleted:
            continue
        total += e.amount_paisa if e.entry_type == "udhaar" else -e.amount_paisa
    return total
