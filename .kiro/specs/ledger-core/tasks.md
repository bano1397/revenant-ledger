# Implementation Plan: ledger-core

## Overview

Implement the Revenant Ledger ledger-core backend in Python/FastAPI, progressing from project scaffolding through database models, Pydantic schemas, service layer, API routes, and finally a full test suite (unit tests + Hypothesis property-based tests). Every step wires into the previous one; no orphaned code is left unintegrated.

## Tasks

- [x] 1. Project scaffolding and configuration
  - [x] 1.1 Create `backend/` directory layout, `pyproject.toml`, and `requirements.txt`
    - Create `backend/` with `app/`, `tests/` sub-directories matching the design layout
    - Add `pyproject.toml` with `[project]` metadata, `[tool.pytest.ini_options]` (`testpaths = ["tests"]`, `addopts = "--tb=short -q"`), and `[tool.hypothesis]` (`max_examples = 200`)
    - Pin dependencies: `fastapi`, `uvicorn[standard]`, `sqlalchemy>=2.0`, `alembic`, `pydantic>=2.0`, `psycopg2-binary`, `pytest`, `hypothesis`, `httpx`
    - _Satisfies: Req 11, Req 12_
    - _Proved by: test suite runs without import errors_

  - [x] 1.2 Create `app/database.py` with sync SQLAlchemy engine and `get_db` dependency
    - Implement `Base`, `engine`, `SessionLocal`, and `get_db()` generator exactly as shown in the design
    - Read `DATABASE_URL` from environment; support both `sqlite:///` and `postgresql+psycopg2://` URLs
    - _Satisfies: Req 7.2 (balance not stored), Req 11_
    - _Proved by: conftest.py fixture creates in-memory SQLite successfully_

  - [x] 1.3 Create `app/main.py` FastAPI entry point with global error handler
    - Instantiate `FastAPI` app; register a global `HTTPException` handler that serialises `detail` as `{"error_code": ..., "message": ...}`
    - Define `app_error(status_code, error_code, message) -> HTTPException` helper in `app/errors.py`
    - Ensure stack traces are never propagated to the caller
    - _Satisfies: Req 10.1–10.6_
    - _Proved by: test_error_responses.py_

  - [x] 1.4 Create `tests/conftest.py` with synchronous pytest fixtures
    - Implement `db` fixture: in-memory SQLite engine, `Base.metadata.create_all`, yield session, dispose
    - Implement `client` fixture: override `get_db`, return `TestClient(app)`
    - _Satisfies: Req 12 (test infrastructure)_
    - _Proved by: all subsequent tests import and use fixtures without error_

- [x] 2. SQLAlchemy models
  - [x] 2.1 Create `app/models/customer.py` — `Customer` and `CustomerAlias` models
    - `Customer`: `id` (UUID string PK), `name` (String non-null), `created_at` (DateTime UTC), `deleted` (Boolean default False)
    - `CustomerAlias`: `id`, `customer_id` (FK → customers.id), `alias`, `created_at`; relationship back to `Customer`
    - _Satisfies: Req 1, Req 2_
    - _Proved by: test_customers.py — create/retrieve round-trip_

  - [x] 2.2 Create `app/models/entry.py` — `Entry` model with constraints and partial index
    - `Entry`: all columns from design including `BigInteger` `amount_paisa`, `SAEnum` for `entry_type` and `status`, nullable confidence fields
    - Add `CheckConstraint("amount_paisa > 0")` and partial unique index `uq_confirmed_photo_entry` (applies only where `source LIKE 'page:%'`)
    - _Satisfies: Req 3, Req 5_
    - _Proved by: test_entries.py — partial index blocks duplicate photo-sourced confirmation_

  - [x] 2.3 Create `app/models/audit.py` — `AuditRecord` model
    - `AuditRecord`: `id`, `action_type`, `record_id`, `record_type`, `actor`, `timestamp`, `snapshot_before` (Text), `snapshot_after` (Text)
    - No `deleted` column; no update/delete routes will be created
    - _Satisfies: Req 9.3_
    - _Proved by: test_audit.py — immutability_

  - [x] 2.4 Create `app/models/__init__.py` and wire models into `Base`
    - Import all three model modules so `Base.metadata.create_all` sees every table
    - _Satisfies: Req 1, Req 3, Req 9_
    - _Proved by: conftest.py `db` fixture creates all tables without errors_

- [x] 3. Pydantic schemas
  - [x] 3.1 Create `app/schemas/common.py` and `app/schemas/entry_enums.py`
    - `ErrorResponse(error_code: str, message: str)`
    - `EntryTypeEnum`, `EntryStatusEnum`, `ConfidenceEnum` string enums
    - _Satisfies: Req 10, Req 11_
    - _Proved by: schemas import cleanly in router modules_

  - [x] 3.2 Create `app/schemas/customer.py` — customer and alias schemas
    - `CustomerCreate(name: str)`, `CustomerUpdate(name: str)`, `CustomerRead`, `AliasCreate`, `AliasRead`, `MergeRequest`
    - All `Read` models use `model_config = {"from_attributes": True}`
    - _Satisfies: Req 1, Req 2_
    - _Proved by: test_customers.py — response shapes match_

  - [x] 3.3 Create `app/schemas/entry.py` — entry schemas with validators
    - `EntryCreate` with `@field_validator("amount_paisa")` (positive integer check) and `@model_validator` (photo-sourced → confidence required, status forced to proposed)
    - `EntryRead`, `EntryUpdate` (with positive-integer validator on optional `amount_paisa`)
    - _Satisfies: Req 3.2–3.6, Req 6.3, Req 11.2, Req 11.5_
    - _Proved by: test_entries.py — validation rejection cases_

  - [x] 3.4 Create `app/schemas/balance.py`, `app/schemas/summary.py`, `app/schemas/audit.py`
    - `BalanceRecord`: `customer_id`, `customer_name`, `balance_paisa: int`, `is_advance: bool`, `days_overdue: int`, `oldest_unpaid_date: Optional[str]`
    - `MonthlySummary`: `year`, `month`, `customer_id`, four integer paisa fields
    - `AuditRecordRead` with `from_attributes = True`
    - _Satisfies: Req 7, Req 8, Req 9_
    - _Proved by: test_balances.py, test_summary.py, test_audit.py — response shapes_

- [x] 4. Service layer
  - [x] 4.1 Create `app/services/audit_writer.py` — `write_audit` helper
    - Implement `write_audit(session, action_type, record_id, record_type, actor, before, after)` exactly as shown in the design
    - Serialise `before`/`after` dicts to JSON strings; caller commits the transaction
    - _Satisfies: Req 9.1, Req 9.2_
    - _Proved by: test_audit.py — audit record created for every mutating operation_

  - [x] 4.2 Create `app/services/balance.py` — `compute_balance_and_overdue` pure function
    - Fetch confirmed non-deleted entries; split into `udhaars` and `jamas`; sort by compound tiebreaker `(entry_date ASC, amount_paisa DESC, item_text ASC, source ASC)`
    - FIFO loop exactly as in the design pseudocode; return `BalanceRecord`
    - Handle all edge cases from the design table (no entries, only udhaar, advance, exact coverage, partial coverage)
    - _Satisfies: Req 7.1–7.7_
    - _Proved by: test_balances.py edge cases; PBT-12c, PBT-7a, PBT-7b, PBT-7c_

  - [x] 4.3 Write unit tests for `compute_balance_and_overdue` edge cases
    - No entries → balance 0, days_overdue 0
    - Only udhaar → oldest unpaid = first udhaar date
    - Total jama > total udhaar → is_advance True, days_overdue 0
    - Exact coverage → balance 0, days_overdue 0
    - Partial coverage → only partially-covered udhaar sets oldest_unpaid_date
    - Same-date entries with tiebreaker: verify deterministic order
    - _Satisfies: Req 7.3–7.6_
    - _Proved by: test_balances.py — FIFO edge case section_

  - [x] 4.4 [PBT] PBT-12c — Balance equals sum(udhaar) minus sum(jama)
    - Generate list of confirmed entries (mixed udhaar/jama); call `GET /balances/{customer_id}`
    - Assert `balance_paisa == sum(udhaar) - sum(jama)` using integer arithmetic
    - _Satisfies: Req 7.1, 12.3_
    - _Proved by: PBT-12c_

  - [x] 4.5 [PBT] PBT-7a — FIFO-allocated jama never exceeds total udhaar
    - Generate arbitrary confirmed udhaar and jama entries; call `compute_balance_and_overdue` directly
    - Assert total allocated jama ≤ total confirmed udhaar amount
    - _Satisfies: Req 7.3, 7.8_
    - _Proved by: PBT-7a_

  - [x] 4.6 [PBT] PBT-7b — FIFO result is insertion-order independent
    - Generate a set of confirmed entries; insert them in two different orders into separate in-memory sessions
    - Assert `oldest_unpaid_date` and `balance_paisa` are identical in both sessions
    - _Satisfies: Req 7.3, 7.9_
    - _Proved by: PBT-7b_

  - [x] 4.7 [PBT] PBT-7c — Advance state implies days_overdue is zero
    - Generate entries where sum(jama) > sum(udhaar); call `GET /balances/{customer_id}`
    - Assert `is_advance == True`, `balance_paisa < 0`, `days_overdue == 0`
    - _Satisfies: Req 7.6, 7.10_
    - _Proved by: PBT-7c_

- [x] 5. Customer and alias routes
  - [x] 5.1 Implement `app/routers/customers.py` — customer CRUD endpoints
    - `POST /customers` → 201 `CustomerRead`, write `customer.create` audit; validate name is non-empty/non-whitespace → 422
    - `GET /customers` → 200 `list[CustomerRead]` (exclude deleted)
    - `GET /customers/{id}` → 200 or 404 `CUSTOMER_NOT_FOUND`
    - `PATCH /customers/{id}` → 200, write `customer.update` audit with before/after
    - `DELETE /customers/{id}?force=false` → 204; 409 `NON_ZERO_BALANCE` if balance ≠ 0 and not forced; 404 if not found
    - Register router in `app/main.py`
    - _Satisfies: Req 1.1–1.9_
    - _Proved by: test_customers.py CRUD happy paths and error cases_

  - [x] 5.2 Write unit tests for customer CRUD (test_customers.py)
    - Happy paths: create, retrieve by id, list, update name, delete with zero balance
    - Name validation: empty string → 422, whitespace-only → 422
    - Delete with non-zero balance, no force → 409 with balance in message
    - Delete with non-zero balance, force=true → 204
    - Retrieve non-existent ID → 404
    - Soft-deleted customer excluded from list
    - Audit record created for create, update, delete
    - _Satisfies: Req 1, Req 9_
    - _Proved by: test_customers.py_

  - [x] 5.3 Implement alias endpoints in `app/routers/customers.py`
    - `POST /customers/{id}/aliases` → 201 `AliasRead`, write `alias.create` audit; 404 if customer not found; 409 if alias already exists for that customer
    - `GET /customers/{id}/aliases` → 200 `list[AliasRead]`
    - `DELETE /customers/{id}/aliases/{alias_id}` → 204, write `alias.delete` audit; 404 if alias not found
    - _Satisfies: Req 2.1, Req 2.2_
    - _Proved by: test_customers.py alias section_

  - [x] 5.4 Write unit tests for alias management (test_customers.py)
    - Add alias → stored, audit record created
    - List aliases for customer
    - Delete alias → removed, audit record created
    - Add duplicate alias → 409
    - Add alias to non-existent customer → 404
    - _Satisfies: Req 2.1, Req 2.2_
    - _Proved by: test_customers.py_

  - [x] 5.5 Implement merge endpoint — `POST /customers/{id}/merge`
    - Reassign all non-deleted entries from source to target (`entry.reassign` audit with actor "system")
    - Reassign all aliases from source to target (`alias.reassign` audit with actor "system")
    - Soft-delete source customer; write `customer.merge_target` audit on target with actor "system"
    - Return 400 `SELF_MERGE` if source == target; 404 if either customer not found
    - _Satisfies: Req 2.3, Req 2.4_
    - _Proved by: test_customers.py merge section_

  - [x] 5.6 Write unit tests for merge (test_customers.py)
    - Merge two customers: all entries reassigned to target, source soft-deleted
    - Aliases from source reassigned to target
    - Audit records created for each reassigned entry and alias with actor "system"
    - Self-merge → 400
    - Merge with non-existent source → 404
    - Merge with non-existent target → 404
    - _Satisfies: Req 2.3, Req 2.4_
    - _Proved by: test_customers.py_

  - [x] 5.7 [PBT] PBT-12b — No duplicate confirmed photo-sourced entries
    - Generate arbitrary `(customer_id, amount_paisa, entry_type, entry_date, photo_source)` tuples
    - Confirm first entry; attempt to confirm second identical entry; assert HTTP 409 `DUPLICATE_ENTRY`
    - _Satisfies: Req 5.1, 5.2_
    - _Proved by: PBT-12b_

- [x] 6. Checkpoint — customer routes
  - Ensure all customer, alias, and merge tests pass. Ask the user if questions arise.

- [x] 7. Entry routes
  - [x] 7.1 Implement `app/routers/entries.py` — entry creation and listing
    - `POST /entries` → 201 `EntryRead`; photo-sourced always `"proposed"` regardless of caller-supplied status; manual with `initial_status="confirmed"` → `"confirmed"` + `entry.create_confirmed` audit; default manual → `"proposed"` + `entry.create` audit
    - `GET /entries` → 200 `list[EntryRead]` filterable by `customer_id`, `status`; exclude deleted
    - `GET /entries/{id}` → 200 or 404 `ENTRY_NOT_FOUND`
    - Register router in `app/main.py`
    - _Satisfies: Req 3.1–3.8, Req 4.6_
    - _Proved by: test_entries.py creation and listing section_

  - [x] 7.2 Write unit tests for entry creation (test_entries.py)
    - Photo-sourced entry → always proposed regardless of status field
    - Manual entry, no initial_status → proposed
    - Manual entry, initial_status=confirmed → confirmed, audit record action_type `entry.create_confirmed`
    - Photo-sourced with initial_status=confirmed in payload → 201, created as proposed (silently overridden, Req 3.2)
    - Missing confidence fields for photo-sourced → 422
    - amount_paisa=0 → 422, negative → 422, float (e.g. 100.5) → 422
    - Reference soft-deleted customer → 404
    - _Satisfies: Req 3, Req 11_
    - _Proved by: test_entries.py_

  - [x] 7.3 Implement entry edit and soft-delete endpoints
    - `PATCH /entries/{id}` → 200 `EntryRead`; update allowed fields (amount_paisa, entry_type, entry_date, notes); write `entry.update` audit with before/after snapshots; 422 if amount_paisa ≤ 0; 404 if not found
    - `DELETE /entries/{id}` → 204; soft-delete; write `entry.delete` audit; 404 if not found
    - _Satisfies: Req 6.1–6.6_
    - _Proved by: test_entries.py edit/delete section_

  - [x] 7.4 Write unit tests for entry edit and soft-delete (test_entries.py)
    - Edit each permitted field; audit record captures before/after
    - Edit amount_paisa to 0 → 422, entry unchanged
    - Edit amount_paisa to negative → 422
    - Edit non-existent entry → 404
    - Soft-delete entry: excluded from GET /entries and balance calculations
    - Soft-delete non-existent entry → 404
    - _Satisfies: Req 6_
    - _Proved by: test_entries.py_

  - [x] 7.5 Implement confirm and unconfirm endpoints
    - `POST /entries/{id}/confirm` → 200 `EntryRead`; transition proposed → confirmed; run duplicate check only for photo-sourced (`source.startswith("page:")`); write `entry.confirm` audit; 409 `ALREADY_CONFIRMED` if already confirmed; 409 `DUPLICATE_ENTRY` if photo-sourced duplicate; 404 if not found
    - `POST /entries/{id}/unconfirm` → 200 `EntryRead`; photo-sourced confirmed → proposed; write `entry.unconfirm` audit; 409 `MANUAL_UNCONFIRM` if manual; 409 `ALREADY_PROPOSED` if already proposed; 404 if not found
    - _Satisfies: Req 4.1–4.5, Req 5.1–5.3, Req 13.1–13.5_
    - _Proved by: test_entries.py confirm/unconfirm section_

  - [x] 7.6 Write unit tests for confirm and unconfirm (test_entries.py)
    - Confirm proposed → confirmed, audit record created
    - Confirm already-confirmed → 409 `ALREADY_CONFIRMED`
    - Confirm photo-sourced duplicate → 409 `DUPLICATE_ENTRY`
    - Two identical manual entries on same day → both confirmable (manual bypass)
    - Unconfirm photo-sourced confirmed entry → proposed, balance updated, audit record
    - Unconfirm manual entry → 409 `MANUAL_UNCONFIRM`
    - Unconfirm already-proposed entry → 409 `ALREADY_PROPOSED`
    - Confirm non-existent entry → 404
    - Unconfirm non-existent entry → 404
    - _Satisfies: Req 4, Req 5, Req 13_
    - _Proved by: test_entries.py_

  - [x] 7.7 [PBT] PBT-12g — Confirm-then-unconfirm restores every balance
    - Record balance before confirmation; confirm a photo-sourced entry; unconfirm it; re-fetch balance
    - Assert balance after unconfirm equals balance before confirm
    - _Satisfies: Req 13.1, 13.4, 12.7_
    - _Proved by: PBT-12g_

  - [x] 7.8 [PBT] PBT-12f — Soft-delete is balance-neutral
    - Create and confirm arbitrary entries; record balance; soft-delete one confirmed entry; re-fetch balance
    - Assert new balance equals balance computed without the deleted entry
    - _Satisfies: Req 6.4, 6.5, 12.6_
    - _Proved by: PBT-12f_

  - [x] 7.9 [PBT] PBT-11a — amount_paisa serialisation round-trip preserves integer
    - Generate arbitrary positive integer `amount_paisa`; create and confirm entry; fetch via `GET /entries/{id}`
    - Assert `response["amount_paisa"]` is a JSON integer with exactly the same value; no float, no truncation
    - _Satisfies: Req 11.1, 11.2, 11.4_
    - _Proved by: PBT-11a_

- [x] 8. Checkpoint — entry routes
  - Ensure all entry creation, edit, delete, confirm, and unconfirm tests pass. Ask the user if questions arise.

- [x] 9. Balance, summary, and audit routes
  - [x] 9.1 Implement `app/routers/balances.py` — balance endpoints
    - `GET /balances` → 200 `list[BalanceRecord]` for all non-deleted customers, sorted by `days_overdue DESC`
    - `GET /balances/{customer_id}` → 200 `BalanceRecord`; 404 `CUSTOMER_NOT_FOUND` if not found
    - Both endpoints call `compute_balance_and_overdue` from `services/balance.py`
    - Register router in `app/main.py`
    - _Satisfies: Req 7.1–7.7_
    - _Proved by: test_balances.py_

  - [x] 9.2 Write unit tests for balance endpoints (test_balances.py)
    - Proposed entries excluded; only confirmed entries count toward balance
    - Advance customer (jama > udhaar): balance negative, days_overdue=0, is_advance=True
    - Days_overdue computed from oldest UNPAID udhaar (not any udhaar)
    - Balance list sorted by days_overdue DESC (advance customers at end)
    - Zero-balance customer: days_overdue=0
    - Non-existent customer_id → 404
    - _Satisfies: Req 4.2, Req 7_
    - _Proved by: test_balances.py_

  - [x] 9.3 Implement `app/routers/summary.py` — monthly summary endpoint
    - `GET /summary?year=&month=&customer_id=` → 200 `MonthlySummary`
    - Compute all four integer fields from confirmed entries only; use `func.sum` (integer columns, no floats)
    - 422 `INVALID_MONTH_FORMAT` if year/month missing or non-integer; 404 if `customer_id` specified but not found
    - When no confirmed entries exist for the month → all four fields = 0
    - Register router in `app/main.py`
    - _Satisfies: Req 8.1–8.6_
    - _Proved by: test_summary.py_

  - [x] 9.4 Write unit tests for monthly summary (test_summary.py)
    - Four fields correct for a month with known entries
    - Month with no confirmed entries → all zeros
    - `total_outstanding_paisa` includes all confirmed entries on or before month end (not just current month)
    - Cross-customer aggregation when no `customer_id` supplied
    - Per-customer filtering when `customer_id` supplied
    - Invalid month format → 422; non-existent customer_id → 404
    - _Satisfies: Req 8_
    - _Proved by: test_summary.py_

  - [x] 9.5 [PBT] PBT-12d — Monthly net_change equals udhaar_total minus jama_total
    - Generate confirmed entries across a single calendar month; call `GET /summary`
    - Assert `net_change_paisa == udhaar_total_paisa - jama_total_paisa` using integer arithmetic
    - _Satisfies: Req 8.1, 8.2, 12.4_
    - _Proved by: PBT-12d_

  - [x] 9.6 Implement `app/routers/audit.py` — read-only audit trail endpoints
    - `GET /entries/{id}/audit` → 200 `list[AuditRecordRead]`; 404 if entry not found
    - `GET /customers/{id}/audit` → 200 `list[AuditRecordRead]`; 404 if customer not found
    - No write endpoints exposed for audit records
    - Register router in `app/main.py`
    - _Satisfies: Req 9.3, Req 9.6_
    - _Proved by: test_audit.py_

  - [x] 9.7 Write unit tests for audit trail (test_audit.py)
    - Audit record created for every action type in the action type table
    - `snapshot_before` and `snapshot_after` contain all changed fields with correct values
    - No HTTP `PUT`/`PATCH`/`DELETE` routes exist for `/audit_records` — verify 405/404
    - Full audit record retrieved by record ID
    - All error responses include `error_code` and `message`; no stack traces
    - All known `error_code` strings return the expected HTTP status code
    - _Satisfies: Req 9, Req 10_
    - _Proved by: test_audit.py_

  - [x] 9.8 [PBT] PBT-12e — Audit snapshot completeness
    - For each mutating action type (create, confirm, unconfirm, edit, delete, merge), generate arbitrary field values and perform the action
    - Assert that every field that changed appears in `snapshot_before` and/or `snapshot_after`
    - _Satisfies: Req 9.1, 9.2, 12.5_
    - _Proved by: PBT-12e_

- [x] 10. Checkpoint — balance, summary, and audit routes
  - Ensure all balance, summary, and audit tests pass. Ask the user if questions arise.

- [x] 11. Integer money invariant validation
  - [x] 11.1 Audit all API response serialisation for integer money
    - Verify that every endpoint that returns `amount_paisa` (entries, balances, summary) serialises it as a JSON integer, not a float
    - Add a regression test that hits each endpoint type and asserts `isinstance(response_json["amount_paisa"], int)` (not float)
    - _Satisfies: Req 11.1–11.3_
    - _Proved by: test_entries.py — integer money section_

- [x] 12. [OPTIONAL/LATER] Alembic migrations
  - [x] 12.1 Initialise Alembic and create initial migration
    - Note: The app uses Base.metadata.create_all for development and testing. Set up Alembic only when preparing for production deployment.
    - Run `alembic init alembic` in `backend/`; configure `env.py` to import `Base` and use `DATABASE_URL`
    - Generate initial migration with `alembic revision --autogenerate -m "initial schema"`
    - Verify migration creates all four tables with correct column types and constraints
    - _Satisfies: Req 1–13 (persistence layer)_
    - _Proved by: migration applies cleanly against a fresh SQLite file_

- [x] 13. Property-based tests (test_properties.py)
  - [x] 13.1 [PBT] PBT-12a — Customer create-retrieve round-trip
    - Use `st.text(min_size=1, max_size=200)` for name (covers Urdu, Roman Urdu, English)
    - Property: `POST /customers` then `GET /customers/{id}` returns same name
    - _Satisfies: Req 1.1, 1.2, 1.3_
    - _Proved by: PBT-12a_

  - [x] 13.2 [PBT] Run full property-based test suite with max_examples=500
    - Update `pyproject.toml` `[tool.hypothesis]` to set `max_examples = 500`
    - Run `pytest tests/test_properties.py --tb=short -q` and confirm all PBTs pass with 500 examples
    - _Satisfies: Req 12_
    - _Proved by: All PBT tests (PBT-7a/7b/7c, PBT-11a, PBT-12a through PBT-12g)_

- [x] 14. Final checkpoint — full suite
  - Run `pytest --tb=short -q` and ensure all tests (unit + property) pass. Ask the user if any questions arise.

## Notes

- Tasks marked with `*` are optional test sub-tasks and can be skipped for a faster MVP build
- Each task references specific requirements for traceability
- Checkpoints at tasks 6, 8, 10, and 14 provide incremental validation gates
- All PBT tasks are annotated with `[PBT]` and reference their property number from the design document
- Unit tests and property tests are complementary — unit tests target specific examples; PBTs cover the full input space
- Money is always integer paisa throughout; no float conversion ever happens in the service or data layer

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "1.3", "1.4"] },
    { "id": 1, "tasks": ["2.1", "2.2", "2.3"] },
    { "id": 2, "tasks": ["2.4"] },
    { "id": 3, "tasks": ["3.1", "3.2", "3.3", "3.4"] },
    { "id": 4, "tasks": ["4.1", "4.2"] },
    { "id": 5, "tasks": ["4.3", "5.1"] },
    { "id": 6, "tasks": ["4.4", "4.5", "4.6", "4.7", "5.2", "5.3"] },
    { "id": 7, "tasks": ["5.4", "5.5"] },
    { "id": 8, "tasks": ["5.6", "7.1"] },
    { "id": 9, "tasks": ["5.7", "7.2", "7.3"] },
    { "id": 10, "tasks": ["7.4", "7.5"] },
    { "id": 11, "tasks": ["7.6", "9.1"] },
    { "id": 12, "tasks": ["7.7", "7.8", "7.9", "9.2", "9.3"] },
    { "id": 13, "tasks": ["9.4", "9.6"] },
    { "id": 14, "tasks": ["9.5", "9.7", "11.1"] },
    { "id": 15, "tasks": ["9.8", "12.1"] },
    { "id": 16, "tasks": ["13.1"] },
    { "id": 17, "tasks": ["13.2"] }
  ]
}
```
