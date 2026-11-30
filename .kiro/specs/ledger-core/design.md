# Design Document

## Overview

Revenant Ledger's **ledger-core** backend implements the foundational data layer and business logic for a single-shopkeeper digital khata: customer management, entry lifecycle (proposed → confirmed), FIFO payment allocation, balance calculation with advance detection, monthly summaries, and a full append-only audit trail.

This spec is a 4-week solo hackathon build. Every design decision favours the simplest approach that satisfies the requirements: synchronous SQLAlchemy sessions, a single SQLite database in development, and a plain pytest + Hypothesis test suite. No concurrency primitives, no message queues, no caches.

### Goals

- Persist customers, entries, and audit records in a relational database.
- Expose a RESTful FastAPI service consumed by the Next.js frontend.
- Enforce the integer-paisa invariant at every boundary.
- Cover every core invariant with a Hypothesis property-based test.

### Non-Goals

- Authentication and multi-tenancy (deferred to a future spec).
- OCR / vision processing (handled by a separate `ocr` spec).
- WhatsApp reminders (handled by a separate `reminders` spec).
- Real-time push / WebSockets.

### Tech Stack

| Layer | Choice | Notes |
|---|---|---|
| Language | Python 3.12 | |
| Framework | FastAPI | Pydantic v2 validation built-in |
| ORM | SQLAlchemy 2.x sync (psycopg2 in prod, sqlite3 in dev) | Synchronous sessions keep the codebase simple for a solo build and make tests straightforward — no event loop management in fixtures. |
| Database | SQLite (dev), PostgreSQL (prod) | |
| Migrations | Alembic | |
| Testing | pytest + Hypothesis | Property tests in `test_properties.py` |
| Deployment | Render (free tier) | |

---

## Architecture

### Component Diagram

```
┌─────────────────────────────────────────────────────────┐
│                    Next.js Frontend                      │
│         (TypeScript, App Router, Tailwind CSS)           │
└──────────────────────────┬──────────────────────────────┘
                           │ HTTPS / JSON
┌──────────────────────────▼──────────────────────────────┐
│                  FastAPI Application                     │
│  ┌────────────┐  ┌──────────────┐  ┌─────────────────┐  │
│  │  routers/  │  │  services/   │  │    schemas/     │  │
│  │ customers  │  │  balance.py  │  │  (Pydantic v2)  │  │
│  │  entries   │  │ audit_writer │  └─────────────────┘  │
│  │  balances  │  └──────────────┘                        │
│  │  summary   │                                          │
│  │   audit    │                                          │
│  └─────────────┘                                         │
│                                                          │
│  ┌──────────────────────────────────────────────────┐   │
│  │                  models/                         │   │
│  │   Customer  CustomerAlias  Entry  AuditRecord    │   │
│  └──────────────────────────────────────────────────┘   │
│                                                          │
│  ┌──────────────────────────────────────────────────┐   │
│  │              database.py (sync engine)           │   │
│  └──────────────────────────────────────────────────┘   │
└──────────────────────────┬──────────────────────────────┘
                           │ SQLAlchemy (sync)
┌──────────────────────────▼──────────────────────────────┐
│           SQLite (dev) / PostgreSQL (prod)               │
└─────────────────────────────────────────────────────────┘
```

### Directory Layout

```
backend/
  app/
    main.py
    database.py
    models/
      customer.py
      entry.py
      audit.py
    schemas/
      customer.py
      entry.py
      audit.py
      common.py
    routers/
      customers.py
      entries.py
      balances.py
      summary.py
      audit.py
    services/
      balance.py
      audit_writer.py
  tests/
    conftest.py
    test_customers.py
    test_entries.py
    test_balances.py
    test_summary.py
    test_audit.py
    test_properties.py
```

---

## Components and Interfaces

### `routers/customers.py`

Handles all customer lifecycle endpoints. Delegates business logic to service functions and calls `write_audit` inside the same database transaction.

**Key interactions:**
- Reads/writes `Customer` and `CustomerAlias` ORM models via the injected `Session`.
- Calls `compute_balance_and_overdue` (from `services/balance.py`) before a delete to check balance.
- Calls `write_audit` (from `services/audit_writer.py`) on every mutating operation.

### `routers/entries.py`

Handles entry creation, editing, confirmation, unconfirmation, and soft-delete.

**Key interactions:**
- Enforces the source→status rule: photo-sourced entries are always created as `"proposed"`.
- On `POST /entries/{id}/confirm`: checks `entry.source` — only runs the partial-unique-index duplicate check if `entry.source.startswith("page:")`. Manual entries skip this check entirely.
- Calls `write_audit` with `action_type = "entry.confirm"` or `"entry.unconfirm"` on status transitions.

### `routers/balances.py`

Serves computed balance records. Stateless — no writes.

**Key interactions:**
- Calls `compute_balance_and_overdue` for each non-deleted customer.
- Returns results sorted by `days_overdue DESC`.

### `routers/summary.py`

Computes monthly aggregations from confirmed entries. Stateless — no writes.

**Key interactions:**
- Filters by `YYYY-MM` month, optional `customer_id`.
- Uses SQLAlchemy `func.sum` with integer columns; never introduces floats.

### `routers/audit.py`

Read-only audit trail access. No write endpoints exposed.

**Key interactions:**
- Returns `AuditRecord` rows filtered by `record_id` (entry or customer).
- No `DELETE` or `PATCH` routes exist for audit records.

### `services/balance.py`

Contains `compute_balance_and_overdue(customer_id, session, today)` — the pure FIFO allocation logic described in the FIFO Allocation Algorithm section.

**Interface:**
```python
def compute_balance_and_overdue(
    customer_id: str,
    session: Session,
    today: date,
) -> BalanceRecord: ...
```

### `services/audit_writer.py`

Contains the `write_audit(...)` helper described in the Audit Trail Design section. Called by all mutating routers inside their database transactions.

**Interface:**
```python
def write_audit(
    session: Session,
    action_type: str,
    record_id: str,
    record_type: str,
    actor: str,
    before: dict | None,
    after: dict | None,
) -> AuditRecord: ...
```

### `app/main.py`

FastAPI application entry point. Registers all routers and a global exception handler that converts `AppError` / `HTTPException` to the `ErrorResponse` JSON shape with `error_code` and `message`. Never exposes stack traces.

---

## Data Models

### `database.py`

```python
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker, DeclarativeBase
from typing import Generator

DATABASE_URL = os.environ["DATABASE_URL"]  # e.g. sqlite:///./dev.db or postgresql+psycopg2://...

engine = create_engine(DATABASE_URL, echo=False)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
```

### `models/customer.py`

```python
from datetime import datetime, timezone
from sqlalchemy import Column, String, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from app.database import Base
import uuid


class Customer(Base):
    __tablename__ = "customers"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    deleted = Column(Boolean, default=False, nullable=False)

    aliases = relationship("CustomerAlias", back_populates="customer", cascade="all, delete-orphan")
    entries = relationship("Entry", back_populates="customer")


class CustomerAlias(Base):
    __tablename__ = "customer_aliases"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    customer_id = Column(String, ForeignKey("customers.id"), nullable=False)
    alias = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    customer = relationship("Customer", back_populates="aliases")
```

### `models/entry.py`

The database column uses `BigInteger` to accommodate large paisa values (e.g. high-value inventory items), while Python/Pydantic always uses native `int`. No application code needs to change — SQLAlchemy maps `BigInteger` columns to Python `int` transparently.

The partial unique index for duplicate prevention applies **only to photo-sourced entries** (rows where `source LIKE 'page:%'`). A shopkeeper can legitimately record two identical manual sales on the same day, so `source = 'manual'` is intentionally excluded from the uniqueness constraint.

> **SQLite note:** SQLite's partial index syntax is the same (`WHERE source LIKE 'page:%'`), but some older SQLite versions may not support `LIKE` in a partial index predicate. The target minimum is SQLite 3.38+ (ships with Python 3.12's bundled SQLite). In PostgreSQL the partial index syntax is natively supported.

```python
from datetime import datetime, timezone
from sqlalchemy import (
    Column, String, Boolean, DateTime, ForeignKey,
    BigInteger, CheckConstraint, Index, Enum as SAEnum, text
)
from sqlalchemy.orm import relationship
from app.database import Base
import uuid


class Entry(Base):
    __tablename__ = "entries"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    customer_id = Column(String, ForeignKey("customers.id"), nullable=False)
    amount_paisa = Column(BigInteger, nullable=False)
    entry_type = Column(SAEnum("udhaar", "jama", name="entry_type_enum"), nullable=False)
    entry_date = Column(String, nullable=False)          # ISO 8601 YYYY-MM-DD stored as text
    source = Column(String, nullable=False)              # "manual" or "page:X:rowY"
    status = Column(
        SAEnum("proposed", "confirmed", name="entry_status_enum"),
        nullable=False,
        default="proposed"
    )
    notes = Column(String, nullable=True)
    deleted = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    # Confidence fields (null for manual entries)
    confidence_amount = Column(
        SAEnum("high", "medium", "low", name="confidence_enum"), nullable=True
    )
    confidence_type = Column(
        SAEnum("high", "medium", "low", name="confidence_enum"), nullable=True
    )
    confidence_date = Column(
        SAEnum("high", "medium", "low", name="confidence_enum"), nullable=True
    )

    customer = relationship("Customer", back_populates="entries")

    __table_args__ = (
        CheckConstraint("amount_paisa > 0", name="ck_entry_amount_positive"),
        # Partial unique index: only prevents duplicates for photo-sourced entries.
        # Manual entries (source = 'manual') are intentionally excluded — a shopkeeper
        # may record two identical manual sales on the same day.
        Index(
            "uq_confirmed_photo_entry",
            "customer_id", "amount_paisa", "entry_type", "entry_date", "source",
            unique=True,
            postgresql_where=text("status = 'confirmed' AND source LIKE 'page:%'"),
            sqlite_where=text("status = 'confirmed' AND source LIKE 'page:%'"),
        ),
    )
```

### `models/audit.py`

```python
from datetime import datetime, timezone
from sqlalchemy import Column, String, DateTime, Text
from app.database import Base
import uuid


class AuditRecord(Base):
    __tablename__ = "audit_records"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    action_type = Column(String, nullable=False)          # e.g. "entry.confirm"
    record_id = Column(String, nullable=False)            # ID of the affected record
    record_type = Column(String, nullable=False)          # "customer" | "entry" | "alias" | "page" | "page_row" | "import"
    actor = Column(String, nullable=False)                # "shopkeeper" | "system"
    timestamp = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    snapshot_before = Column(Text, nullable=True)         # JSON string
    snapshot_after = Column(Text, nullable=True)          # JSON string

    # No update or delete routes are exposed for this table — append-only by design.
```

---

## Pydantic Schemas

### `schemas/common.py`

```python
from pydantic import BaseModel

class ErrorResponse(BaseModel):
    error_code: str
    message: str
```

### Enums (`schemas/entry.py`)

```python
from enum import Enum

class EntryTypeEnum(str, Enum):
    udhaar = "udhaar"
    jama = "jama"

class EntryStatusEnum(str, Enum):
    proposed = "proposed"
    confirmed = "confirmed"

class ConfidenceEnum(str, Enum):
    high = "high"
    medium = "medium"
    low = "low"
```

### `schemas/customer.py`

```python
from pydantic import BaseModel
from datetime import datetime
from typing import Optional

class CustomerCreate(BaseModel):
    name: str

class CustomerUpdate(BaseModel):
    name: str

class CustomerRead(BaseModel):
    id: str
    name: str
    created_at: datetime
    deleted: bool

    model_config = {"from_attributes": True}

class AliasCreate(BaseModel):
    alias: str

class AliasRead(BaseModel):
    id: str
    customer_id: str
    alias: str
    created_at: datetime

    model_config = {"from_attributes": True}

class MergeRequest(BaseModel):
    source_customer_id: str
    target_customer_id: str
```

### `schemas/entry.py` (key schemas shown in full)

```python
from pydantic import BaseModel, model_validator, field_validator
from datetime import datetime
from typing import Optional
from .entry_enums import EntryTypeEnum, EntryStatusEnum, ConfidenceEnum

INVALID_SOURCE_STATUS_COMBINATIONS = {
    # Photo-sourced entries may not be created directly as confirmed via the API.
    # The confirm endpoint must be used instead.
}

class EntryCreate(BaseModel):
    customer_id: str
    amount_paisa: int
    entry_type: EntryTypeEnum
    entry_date: str           # ISO 8601 YYYY-MM-DD
    source: str
    notes: Optional[str] = None
    # Only honoured when source == "manual"; ignored otherwise.
    initial_status: Optional[EntryStatusEnum] = None

    # Confidence fields — required when source is not "manual"
    confidence_amount: Optional[ConfidenceEnum] = None
    confidence_type: Optional[ConfidenceEnum] = None
    confidence_date: Optional[ConfidenceEnum] = None

    @field_validator("amount_paisa")
    @classmethod
    def must_be_positive_integer(cls, v: int) -> int:
        if not isinstance(v, int) or isinstance(v, bool) or v <= 0:
            raise ValueError("amount_paisa must be a positive integer")
        return v

    @model_validator(mode="after")
    def validate_source_status(self) -> "EntryCreate":
        # Photo-sourced entries are always created as "proposed" regardless of
        # initial_status supplied by the caller.
        if self.source != "manual":
            # Force proposed; any caller-supplied initial_status is silently overridden
            # at the service layer (not an error — just ignored).
            if self.confidence_amount is None or self.confidence_type is None or self.confidence_date is None:
                raise ValueError(
                    "confidence_amount, confidence_type, and confidence_date are "
                    "required for photo-sourced entries"
                )
        return self


class EntryRead(BaseModel):
    id: str
    customer_id: str
    amount_paisa: int
    entry_type: EntryTypeEnum
    entry_date: str
    source: str
    status: EntryStatusEnum
    notes: Optional[str]
    deleted: bool
    created_at: datetime
    confidence_amount: Optional[ConfidenceEnum]
    confidence_type: Optional[ConfidenceEnum]
    confidence_date: Optional[ConfidenceEnum]

    model_config = {"from_attributes": True}


class EntryUpdate(BaseModel):
    amount_paisa: Optional[int] = None
    entry_type: Optional[EntryTypeEnum] = None
    entry_date: Optional[str] = None
    notes: Optional[str] = None

    @field_validator("amount_paisa")
    @classmethod
    def must_be_positive_integer(cls, v: Optional[int]) -> Optional[int]:
        if v is not None:
            if not isinstance(v, int) or isinstance(v, bool) or v <= 0:
                raise ValueError("amount_paisa must be a positive integer")
        return v
```

### `schemas/balance.py`

```python
from pydantic import BaseModel
from typing import Optional

class BalanceRecord(BaseModel):
    customer_id: str
    customer_name: str
    balance_paisa: int          # Negative means advance (overpaid)
    is_advance: bool            # True when balance_paisa < 0
    days_overdue: int           # 0 when no unpaid udhaar or balance <= 0
    oldest_unpaid_date: Optional[str]  # ISO date of oldest unpaid udhaar, or None

    model_config = {"from_attributes": False}
```

### `schemas/summary.py`

```python
from pydantic import BaseModel

class MonthlySummary(BaseModel):
    year: int
    month: int                       # 1–12
    customer_id: Optional[str]       # None = all customers
    udhaar_total_paisa: int
    jama_total_paisa: int
    net_change_paisa: int            # udhaar_total - jama_total
    total_outstanding_paisa: int     # cumulative balance up to end of month
```

### `schemas/audit.py`

```python
from pydantic import BaseModel
from datetime import datetime
from typing import Optional

class AuditRecordRead(BaseModel):
    id: str
    action_type: str
    record_id: str
    record_type: str
    actor: str
    timestamp: datetime
    snapshot_before: Optional[str]   # JSON string
    snapshot_after: Optional[str]    # JSON string

    model_config = {"from_attributes": True}
```

---

## API Routes

### Customer Endpoints

| Method | Path | Request body | Success | Description |
|---|---|---|---|---|
| POST | `/customers` | `CustomerCreate` | 201 `CustomerRead` | Create a new customer |
| GET | `/customers` | — | 200 `list[CustomerRead]` | List all non-deleted customers |
| GET | `/customers/{id}` | — | 200 `CustomerRead` | Get customer by ID |
| PATCH | `/customers/{id}` | `CustomerUpdate` | 200 `CustomerRead` | Update customer name |
| DELETE | `/customers/{id}?force=false` | — | 204 | Soft-delete customer |

Error cases: 404 if `{id}` not found; 409 if balance ≠ 0 and `force=false`.

### Alias Endpoints

| Method | Path | Request body | Success | Description |
|---|---|---|---|---|
| POST | `/customers/{id}/aliases` | `AliasCreate` | 201 `AliasRead` | Add alias to customer |
| GET | `/customers/{id}/aliases` | — | 200 `list[AliasRead]` | List all aliases |
| DELETE | `/customers/{id}/aliases/{alias_id}` | — | 204 | Remove alias |

### Merge Endpoint

| Method | Path | Request body | Success | Description |
|---|---|---|---|---|
| POST | `/customers/{id}/merge` | `MergeRequest` | 200 `CustomerRead` | Merge source into target customer |

Error cases: 400 if source and target IDs are identical; 404 if either customer not found.

### Entry Endpoints

| Method | Path | Request body | Success | Description |
|---|---|---|---|---|
| POST | `/entries` | `EntryCreate` | 201 `EntryRead` | Create a new entry |
| GET | `/entries` | — | 200 `list[EntryRead]` | List entries (filterable by `customer_id`, `status`) |
| GET | `/entries/{id}` | — | 200 `EntryRead` | Get entry by ID |
| PATCH | `/entries/{id}` | `EntryUpdate` | 200 `EntryRead` | Edit entry fields |
| DELETE | `/entries/{id}` | — | 204 | Soft-delete entry |
| POST | `/entries/{id}/confirm` | — | 200 `EntryRead` | Confirm a proposed entry |
| POST | `/entries/{id}/unconfirm` | — | 200 `EntryRead` | Unconfirm a photo-sourced confirmed entry |

Error cases: 404 if `{id}` not found; 409 on duplicate confirmation or already-confirmed/proposed state mismatch; 422 on invalid field values.

### Balance Endpoints

| Method | Path | Request body | Success | Description |
|---|---|---|---|---|
| GET | `/balances` | — | 200 `list[BalanceRecord]` | All customers sorted by days_overdue DESC |
| GET | `/balances/{customer_id}` | — | 200 `BalanceRecord` | Balance for a single customer |

### Monthly Summary Endpoint

| Method | Path | Query params | Success | Description |
|---|---|---|---|---|
| GET | `/summary` | `year`, `month`, `customer_id?` | 200 `MonthlySummary` | Monthly aggregation |

Error cases: 422 if `year`/`month` are missing or invalid; 404 if `customer_id` does not exist.

### Audit Endpoints

| Method | Path | Success | Description |
|---|---|---|---|
| GET | `/entries/{id}/audit` | 200 `list[AuditRecordRead]` | Audit trail for an entry |
| GET | `/customers/{id}/audit` | 200 `list[AuditRecordRead]` | Audit trail for a customer |

---

## FIFO Allocation Algorithm

FIFO allocation distributes confirmed Jama payments against confirmed Udhaar entries for a given customer in ascending date order, with a deterministic tiebreaker to satisfy PBT-7b (insertion-order independence).

### Sort Key

```python
key = (entry_date ASC, amount_paisa DESC, notes ASC NULLS LAST, source ASC)
```

The compound tiebreaker ensures that two udhaar entries on the same date are always processed in a reproducible order regardless of when they were inserted into the database. This is what makes PBT-7b's insertion-order-independence property hold.

### Pseudocode

```python
def compute_balance_and_overdue(
    customer_id: str,
    session: Session,
    today: date,
) -> BalanceRecord:
    # 1. Fetch all confirmed, non-deleted entries for the customer
    entries = (
        session.query(Entry)
        .filter(
            Entry.customer_id == customer_id,
            Entry.status == "confirmed",
            Entry.deleted == False,
        )
        .all()
    )

    udhaars = sorted(
        [e for e in entries if e.entry_type == "udhaar"],
        key=lambda e: (e.entry_date, -e.amount_paisa, e.notes or "", e.source),
    )
    jamas = sorted(
        [e for e in entries if e.entry_type == "jama"],
        key=lambda e: (e.entry_date, -e.amount_paisa, e.notes or "", e.source),
    )

    # 2. Compute raw balance
    total_udhaar = sum(e.amount_paisa for e in udhaars)
    total_jama = sum(e.amount_paisa for e in jamas)
    balance = total_udhaar - total_jama

    # 3. FIFO allocation to find unpaid udhaars
    remaining_jama = total_jama
    oldest_unpaid_date = None

    for u in udhaars:
        if remaining_jama >= u.amount_paisa:
            remaining_jama -= u.amount_paisa
        else:
            # This udhaar is partially or fully unpaid
            if oldest_unpaid_date is None:
                oldest_unpaid_date = u.entry_date
            # Continue — remaining_jama is now 0 or partial but we keep iterating
            remaining_jama = 0

    # 4. Days overdue
    if balance <= 0 or oldest_unpaid_date is None:
        days_overdue = 0
        is_advance = balance < 0
    else:
        days_overdue = (today - date.fromisoformat(oldest_unpaid_date)).days
        is_advance = False

    return BalanceRecord(
        customer_id=customer_id,
        customer_name=...,  # fetched from session
        balance_paisa=balance,
        is_advance=is_advance,
        days_overdue=days_overdue,
        oldest_unpaid_date=oldest_unpaid_date,
    )
```

### Edge Cases

| Scenario | Expected behaviour |
|---|---|
| No entries at all | balance = 0, days_overdue = 0, is_advance = False |
| Only udhaar, no jama | oldest unpaid = first udhaar date; days_overdue computed from that date |
| Total jama > total udhaar | balance < 0, is_advance = True, days_overdue = 0 |
| All jama exactly covers all udhaar | balance = 0, days_overdue = 0 |
| Jama on same date as udhaar | Sorted by amount DESC then source ASC for determinism |
| One udhaar partially covered | Only that entry contributes to oldest_unpaid_date |
| Customer has only proposed entries | All excluded; computed as if no entries exist |

---

## Audit Trail Design

### Append-Only Guarantee

- No `UPDATE` or `DELETE` route is exposed for `audit_records`.
- The `AuditRecord` SQLAlchemy model has no soft-delete column.
- Application code calls `write_audit(...)` then commits inside the same transaction as the primary change, ensuring atomicity.

### `write_audit` Helper

```python
import json
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from app.models.audit import AuditRecord


def write_audit(
    session: Session,
    action_type: str,
    record_id: str,
    record_type: str,
    actor: str,
    before: dict | None,
    after: dict | None,
) -> AuditRecord:
    record = AuditRecord(
        action_type=action_type,
        record_id=record_id,
        record_type=record_type,
        actor=actor,
        timestamp=datetime.now(timezone.utc),
        snapshot_before=json.dumps(before) if before is not None else None,
        snapshot_after=json.dumps(after) if after is not None else None,
    )
    session.add(record)
    # Caller is responsible for committing the enclosing transaction.
    return record
```

### Action Type Strings

| action_type | Triggered by |
|---|---|
| `customer.create` | POST /customers |
| `customer.update` | PATCH /customers/{id} |
| `customer.delete` | DELETE /customers/{id} |
| `customer.merge_target` | POST /customers/{id}/merge (target record updated) |
| `alias.create` | POST /customers/{id}/aliases |
| `alias.delete` | DELETE /customers/{id}/aliases/{alias_id} |
| `alias.reassign` | merge cascade — actor "system" |
| `entry.create` | POST /entries (proposed) |
| `entry.create_confirmed` | POST /entries with manual + confirmed initial_status |
| `entry.confirm` | POST /entries/{id}/confirm |
| `entry.unconfirm` | POST /entries/{id}/unconfirm |
| `entry.update` | PATCH /entries/{id} |
| `entry.delete` | DELETE /entries/{id} |
| `entry.reassign` | merge cascade — actor "system" |

The page-review spec writes further action types with the same `write_audit` helper: `page.upload`, `page.create`, `page.read_failed` (record type `page`), `page_row.create`, `page_row.update`, `page_row.confirm`, `page_row.reject`, `page_row.restore`, `page_row.link_customer` (record type `page_row`) and `import.create` (record type `import`). Actors are `"shopkeeper"` or `"system"`. See the ledger-core requirements Glossary for the table.

### JSON Snapshot Format

```json
{
  "id": "abc-123",
  "customer_id": "def-456",
  "amount_paisa": 50000,
  "entry_type": "udhaar",
  "entry_date": "2024-11-01",
  "source": "manual",
  "status": "proposed",
  "notes": null,
  "deleted": false
}
```

All monetary values in snapshots are integers (paisa). No floats, no rupees.

---

## Error Handling

### `AppError` Class

```python
from fastapi import HTTPException


def app_error(status_code: int, error_code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"error_code": error_code, "message": message},
    )
```

FastAPI's exception handler converts `HTTPException.detail` to the JSON body automatically. Stack traces are never included.

### Error Code Table

| error_code | HTTP | Trigger |
|---|---|---|
| `CUSTOMER_NOT_FOUND` | 404 | Customer ID does not exist or is soft-deleted |
| `ENTRY_NOT_FOUND` | 404 | Entry ID does not exist |
| `ALIAS_NOT_FOUND` | 404 | Alias ID does not exist |
| `AUDIT_NOT_FOUND` | 404 | Audit record ID does not exist |
| `INVALID_AMOUNT` | 422 | amount_paisa is not a positive integer |
| `INVALID_DATE_FORMAT` | 422 | Date string is not ISO 8601 |
| `INVALID_MONTH_FORMAT` | 422 | Month string is not YYYY-MM |
| `MISSING_REQUIRED_FIELD` | 422 | Required field absent in request |
| `FLOAT_MONEY_VALUE` | 422 | Monetary value is a float, not an integer |
| `DUPLICATE_ENTRY` | 409 | Confirming a photo-sourced entry would duplicate an existing confirmed entry |
| `ALREADY_CONFIRMED` | 409 | Entry is already confirmed |
| `ALREADY_PROPOSED` | 409 | Entry is already proposed (unconfirm attempted on proposed entry) |
| `MANUAL_UNCONFIRM` | 409 | Attempted to unconfirm a manual entry |
| `NON_ZERO_BALANCE` | 409 | Delete attempted on customer with non-zero balance without Force_Flag |
| `SELF_MERGE` | 400 | Merge source and target IDs are identical |
| `CUSTOMER_DELETED` | 404 | Entry creation references a soft-deleted customer |

---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Customer create-retrieve round-trip

*For any* valid customer name (including Urdu, Roman Urdu, or English strings), creating a customer and then retrieving it by the returned identifier yields a record whose name is identical to the name supplied at creation.

**Validates: Requirements 1.1, 1.2, 1.3**

---

### Property 2: Customer list excludes soft-deleted records

*For any* set of customers where some are soft-deleted and some are not, the default listing endpoint returns only non-deleted customers, regardless of creation or deletion order.

**Validates: Requirements 1.8**

---

### Property 3: Alias search covers primary name and all aliases

*For any* customer with one or more aliases, searching by any individual alias string returns the customer, and searching by the primary name also returns the customer.

**Validates: Requirements 2.5**

---

### Property 4: No duplicate confirmed photo-sourced entries (photo-sourced only)

*For any* photo-sourced entry (where `source` starts with `"page:"`), if that entry has already been confirmed, attempting to confirm a second entry with the same (customer_id, amount_paisa, entry_type, entry_date, source) tuple SHALL be rejected with HTTP 409.

**Note:** This constraint intentionally does not apply to manual entries (`source = "manual"`). A shopkeeper may legitimately record two identical manual sales on the same day (e.g. the same customer buying milk for the same amount twice), and both confirmations must succeed.

**Validates: Requirements 5.1, 5.2**

---

### Property 5: Proposed entries are excluded from balance

*For any* customer and any set of confirmed and proposed entries, the balance computation is identical to the computation that would result if all proposed entries were absent — proposed entries contribute zero to the balance.

**Validates: Requirements 4.2, 7.1**

---

### Property 6: Balance equals sum(udhaar) − sum(jama)

*For any* set of confirmed entries for a customer, the balance returned by the API equals the integer result of (sum of all confirmed udhaar amount_paisa) − (sum of all confirmed jama amount_paisa), using only integer arithmetic.

**Validates: Requirements 7.1, 12.3**

---

### Property 7: FIFO-allocated jama never exceeds total udhaar

*For any* sequence of confirmed udhaar and jama entries for a customer, the total paisa allocated from jama payments to udhaar entries under FIFO allocation never exceeds the total confirmed udhaar amount for that customer.

**Validates: Requirements 7.3, 7.8**

---

### Property 8: FIFO result is insertion-order independent

*For any* customer's confirmed entries, the FIFO allocation result (which udhaar entries are unpaid and by how much) is identical regardless of the order in which jama entries were inserted into the database.

**Validates: Requirements 7.3, 7.9**

---

### Property 9: Advance state implies Days_Overdue is zero

*For any* customer where the sum of confirmed jama amounts exceeds the sum of confirmed udhaar amounts, the balance is negative (advance state) and Days_Overdue is 0.

**Validates: Requirements 7.6, 7.10**

---

### Property 10: Monthly net_change equals udhaar_total minus jama_total

*For any* calendar month and any set of confirmed entries, the `net_change_paisa` value in the monthly summary equals `udhaar_total_paisa` minus `jama_total_paisa` for that month, computed using integer arithmetic.

**Validates: Requirements 8.1, 8.2, 12.4**

---

### Property 11: Audit record before/after snapshots account for every changed field

*For any* action that produces an Audit_Record (create, confirm, unconfirm, edit, soft-delete, merge), the `snapshot_before` and `snapshot_after` fields in the Audit_Record together contain an entry for every field that changed as a result of the action.

**Validates: Requirements 9.1, 9.2, 12.5**

---

### Property 12: Soft-deleting an entry is equivalent to it never having been confirmed

*For any* confirmed entry, soft-deleting it and then computing the affected customer's balance yields the same result as if that entry had never been confirmed at all.

**Validates: Requirements 6.4, 6.5, 12.6**

---

### Property 13: Confirm-then-unconfirm restores balance

*For any* photo-sourced entry that is confirmed and then unconfirmed, the affected customer's balance is restored to exactly what it was before the confirmation step.

**Validates: Requirements 13.1, 13.4, 12.7**

---

### Property 14: Serialization round-trip preserves integer amount_paisa

*For any* arbitrary positive integer `amount_paisa` value, serialising an Entry to JSON and deserialising it returns an identical integer `amount_paisa` value — no loss, truncation, or type change.

**Validates: Requirements 11.1, 11.2, 11.4**

---

## Testing Strategy

### Setup

```toml
# pyproject.toml (excerpt)
[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "--tb=short -q"

[tool.hypothesis]
max_examples = 200
deriving = true
```

### Synchronous Test Fixtures (`tests/conftest.py`)

```python
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient
from app.database import Base, get_db
from app.main import app


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with sessionmaker(engine)() as session:
        yield session
    engine.dispose()


@pytest.fixture
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)
```

No event loop management required. Each test function gets a fresh in-memory SQLite database.

### Hypothesis Strategies

```python
from hypothesis import given, settings
from hypothesis import strategies as st

# Reusable strategies
valid_name = st.text(min_size=1, max_size=200)
positive_paisa = st.integers(min_value=1, max_value=10_000_000_00)  # up to 10 crore rupees
iso_date = st.dates(
    min_value=date(2000, 1, 1),
    max_value=date(2099, 12, 31),
).map(lambda d: d.isoformat())
entry_type = st.sampled_from(["udhaar", "jama"])
confidence = st.sampled_from(["high", "medium", "low"])
photo_source = st.from_regex(r"page:[0-9]+:row[0-9]+", fullmatch=True)
```

### PBT Configuration

Each property test runs a minimum of 200 iterations (configured via `max_examples = 200`). Each test is tagged with a comment referencing the design property it validates:

```python
# Feature: ledger-core, Property 6: balance equals sum(udhaar) - sum(jama)
@given(entries=st.lists(entry_strategy, min_size=0, max_size=20))
@settings(max_examples=200)
def test_pbt_12c_balance_formula(client, entries):
    ...
```

### Coverage Map

#### Property-Based Tests (`test_properties.py`)

| Test ID | Design Property | Requirement(s) |
|---|---|---|
| PBT-12a | Property 1 — customer create-retrieve round-trip | Req 1.1, 1.2, 1.3 |
| PBT-12b | Property 4 — no duplicate confirmed photo-sourced entries | Req 5.1, 5.2 |
| PBT-12c | Property 6 — balance equals sum(udhaar) − sum(jama) | Req 7.1, 12.3 |
| PBT-7a | Property 7 — FIFO-allocated jama never exceeds total udhaar | Req 7.3, 7.8 |
| PBT-7b | Property 8 — FIFO result is insertion-order independent | Req 7.3, 7.9 |
| PBT-7c | Property 9 — advance state implies Days_Overdue is zero | Req 7.6, 7.10 |
| PBT-12d | Property 10 — monthly net_change equals udhaar_total minus jama_total | Req 8.1, 12.4 |
| PBT-12e | Property 11 — audit snapshots cover every changed field | Req 9.1, 9.2, 12.5 |
| PBT-12f | Property 12 — soft-delete is equivalent to never confirmed | Req 6.4, 6.5, 12.6 |
| PBT-12g | Property 13 — confirm-then-unconfirm restores balance | Req 13.1, 13.4, 12.7 |
| PBT-11a | Property 14 — serialisation round-trip preserves integer amount_paisa | Req 11.1, 11.2, 11.4 |

#### Unit / Example-Based Tests

| Test file | Area | Coverage |
|---|---|---|
| `test_customers.py` | Customer CRUD | Create, retrieve, update, delete (zero balance), delete with force flag, 404 on missing ID |
| `test_customers.py` | Alias management | Add alias, list aliases, remove alias, audit record on add |
| `test_customers.py` | Merge | Entries and aliases reassigned, source soft-deleted, Audit_Records with actor "system", 400 on self-merge |
| `test_entries.py` | Entry creation | Manual proposed, manual direct-to-confirmed, photo-sourced forced to proposed, confidence fields stored |
| `test_entries.py` | Validation | Float amount → 422, zero amount → 422, negative amount → 422, missing confidence for photo-sourced → 422 |
| `test_entries.py` | Confirmation | Proposed → confirmed, already confirmed → 409, non-existent → 404 |
| `test_entries.py` | Unconfirmation | Confirmed photo-sourced → proposed, manual → 409, already proposed → 409, non-existent → 404 |
| `test_entries.py` | Duplicate prevention | Two identical photo-sourced entries: second confirm → 409 (Req 5.2) |
| `test_entries.py` | Duplicate prevention (manual) | **Two identical manual entries on same day are both confirmable (Req 5.3)** — example-based unit test |
| `test_entries.py` | Editing | Edit each permitted field, audit record with before/after values, non-positive amount → 422 |
| `test_entries.py` | Soft-delete | Entry soft-deleted, excluded from queries and balance |
| `test_balances.py` | Balance retrieval | Sorted by days_overdue DESC, advance labelling, zero balance edge case |
| `test_summary.py` | Monthly summary | Empty month → all zeros, cross-customer aggregation, per-customer filtering, invalid format → 422 |
| `test_audit.py` | Audit trail | Record created for every action type, immutability (no modification endpoint), full field retrieval by ID |
| `test_audit.py` | Error responses | `error_code` and `message` present for every 4xx, no stack traces, consistent error_code strings |

### Running the Test Suite

```bash
pytest --tb=short -q
```

For property tests only:

```bash
pytest tests/test_properties.py --tb=short -q
```
