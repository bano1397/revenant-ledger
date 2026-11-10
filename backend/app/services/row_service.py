"""row_service: review operations on Page_Rows (edit, reject, restore, customer actions).

Confirm and confirm-all are added to this module by a later task.

Rules kept here:

- every operation loads the row with ``SELECT ... FOR UPDATE`` (a no-op on
  SQLite) and checks the status state machine before changing anything;
- an edit validates the whole patch first, so a rejected request changes
  nothing; unchanged values are skipped silently;
- audit records are written in the same transaction as the change; services
  commit once, callers roll back on ``HTTPException``;
- Correction_Records are written only AFTER the edit commits, and a failure
  there becomes a ``CORRECTION_LOG_FAILED`` notice, never an error;
- nothing here logs field values.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.page import Page
from app.models.page_row import PageRow
from app.schemas.page_review import (
    ConfirmAllResponse,
    CustomerActionResponse,
    Notice,
    PageRowRead,
    RowEditResponse,
    RowPatch,
    SkippedRow,
)
from app.services import row_rules
from app.services.audit_writer import write_audit
from app.services.corrections_logger import (
    CorrectionInput,
    CorrectionLogError,
    CorrectionsLogger,
)
from app.services.cropping import render_crop
from app.services.customer_service import create_alias_record, create_customer_record
from app.services.entry_service import confirm_entry_record, create_entry_record
from app.services.image_store import ImageNotFoundError, ImageStore
from app.services.messages import ErrorCode, notice, page_error
from app.services.name_matcher import (
    CustomerDirectory,
    match,
    name_key,
    should_auto_link,
)
from app.services.row_view import crop_url, row_read_model

__all__ = [
    "load_row_for_update",
    "edit_row",
    "reject_row",
    "restore_row",
    "recompute_page_status",
    "link_customer",
    "create_customer",
    "confirm_row",
    "confirm_all",
]

logger = logging.getLogger(__name__)

# Fixed application order for an edit (matches row_rules.validate_patch).
_EDIT_ORDER = ("date", "customer", "item", "amount_paisa", "type")
_MAX_CUSTOMER_LENGTH = row_rules.MAX_CUSTOMER_LENGTH


# --------------------------------------------------------------------------
# Loading and state checks
# --------------------------------------------------------------------------
def load_row_for_update(db: Session, page: Page, row_id: str) -> PageRow:
    """Load the row of ``page`` with a row lock; ``ROW_NOT_FOUND`` (404) if absent."""
    row = db.scalars(
        select(PageRow)
        .where(PageRow.id == row_id, PageRow.page_id == page.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).first()
    if row is None:
        raise page_error(404, ErrorCode.ROW_NOT_FOUND)
    return row


def _require_proposed(row: PageRow) -> None:
    if row.status == "confirmed":
        raise page_error(409, ErrorCode.ROW_ALREADY_CONFIRMED)
    if row.status == "rejected":
        raise page_error(409, ErrorCode.ROW_ALREADY_REJECTED)


def _snapshot(row: PageRow) -> dict[str, Any]:
    """Row state for audit records: Current_Values, flags, link and status."""
    data: dict[str, Any] = {
        "page_id": row.page_id,
        "line_number": row.line_number,
        "status": row.status,
        "customer_id": row.customer_id,
        "link_status": row.link_status,
        "entry_id": row.entry_id,
    }
    for name in _EDIT_ORDER:
        data[name] = getattr(row, f"{name}_current")
        data[f"{name}_confidence"] = getattr(row, f"{name}_confidence")
        data[f"{name}_unclear"] = bool(getattr(row, f"{name}_unclear"))
        data[f"{name}_edited"] = bool(getattr(row, f"{name}_edited"))
    return data


def _active_customer(db: Session, customer_id: str) -> Customer:
    customer = db.get(Customer, customer_id)
    if customer is None or customer.deleted:
        raise page_error(404, ErrorCode.CUSTOMER_NOT_FOUND)
    return customer


def _read_model(db: Session, page: Page, row: PageRow) -> PageRowRead:
    return row_read_model(db, page, row, CustomerDirectory.load(db))


# --------------------------------------------------------------------------
# Page status
# --------------------------------------------------------------------------
def recompute_page_status(db: Session, page: Page) -> str:
    """Set ``reviewed`` / ``ready_for_review`` from the rows. Does not commit.

    Only a Page that is already ``ready_for_review`` or ``reviewed`` changes;
    queued, reading and pending_read Pages are left alone.
    """
    db.flush()
    if page.status not in ("ready_for_review", "reviewed"):
        return page.status
    has_proposed = (
        db.scalars(
            select(PageRow.id)
            .where(PageRow.page_id == page.id, PageRow.status == "proposed")
            .limit(1)
        ).first()
        is not None
    )
    page.status = "ready_for_review" if has_proposed else "reviewed"
    return page.status


# --------------------------------------------------------------------------
# Link helpers
# --------------------------------------------------------------------------
def _rematch_and_auto_link(db: Session, row: PageRow) -> None:
    """Run the Name_Matcher on the row's customer text; link only on ``exact``."""
    directory = CustomerDirectory.load(db)
    outcome = match(row.customer_current, directory)
    if not should_auto_link(outcome):
        return
    before = {"customer_id": row.customer_id, "link_status": row.link_status}
    row.customer_id = outcome.candidates[0].customer_id
    row.link_status = "auto_exact"
    write_audit(
        db,
        "page_row.link_customer",
        row.id,
        "page_row",
        "system",
        before,
        {"customer_id": row.customer_id, "link_status": row.link_status},
    )


# --------------------------------------------------------------------------
# Edit
# --------------------------------------------------------------------------
def _patch_mapping(patch: Mapping[str, Any] | RowPatch) -> dict[str, Any]:
    """Only the keys the client sent (``model_fields_set`` for a `RowPatch`)."""
    if isinstance(patch, RowPatch):
        return {name: getattr(patch, name) for name in patch.model_fields_set}
    return dict(patch)


def _correction_inputs(
    page: Page, row: PageRow, changes: list[tuple[str, Any, Any]]
) -> list[CorrectionInput]:
    """Build the inputs while the row is still loaded (before the commit expires it).

    ``changes`` holds ``(field, previous_value, new_value)``. ``ai_value`` is
    the AI_Value, ``None`` when the AI left the field unclear (Requirement 7).
    """
    bbox = {
        "x_min": row.bbox_x_min,
        "y_min": row.bbox_y_min,
        "x_max": row.bbox_x_max,
        "y_max": row.bbox_y_max,
    }
    url = crop_url(page.id, row.id)
    return [
        CorrectionInput(
            page_id=page.id,
            page_number=page.page_number,
            row_id=row.id,
            line_number=row.line_number,
            field=field,
            ai_value=getattr(row, f"{field}_ai"),
            corrected_value=new,
            previous_value=previous,
            bbox=bbox,
            crop_url=url,
            model_used=page.model_used,
        )
        for field, previous, new in changes
    ]


def _write_corrections(
    store: ImageStore,
    corrections: CorrectionsLogger,
    image_key: str,
    inputs: list[CorrectionInput],
) -> list[Notice]:
    """Render the crop once, then write one record per changed field.

    Never raises. A failure is logged with the exception class and ids only (no
    field values) and returned as one ``CORRECTION_LOG_FAILED`` notice.
    """
    if not inputs:
        return []
    first = inputs[0]
    try:
        image = store.load(image_key)
        bbox = tuple(first.bbox[k] for k in ("x_min", "y_min", "x_max", "y_max"))
        png = render_crop(image, bbox).png
        for data in inputs:
            corrections.write(data, png)
    except Exception as exc:  # noqa: BLE001 - logging must never fail the edit
        # CorrectionLogError, ImageNotFoundError and OSError are the expected
        # ones; anything else (e.g. an undecodable image) is treated the same.
        expected = isinstance(exc, (CorrectionLogError, ImageNotFoundError, OSError))
        log = logger.warning if expected else logger.error
        log(
            "correction log failed page=%s row=%s error=%s",
            first.page_id,
            first.row_id,
            type(exc).__name__,
        )
        return [Notice(**notice(ErrorCode.CORRECTION_LOG_FAILED))]
    return []


def edit_row(
    db: Session,
    page: Page,
    row_id: str,
    patch: Mapping[str, Any] | RowPatch,
    corrections: CorrectionsLogger,
    store: ImageStore,
) -> RowEditResponse:
    """Apply a PATCH to a `proposed` row (Requirements 3.6 to 3.16, 7).

    Order: lock, status check, validate everything, apply changed fields in the
    order date, customer, item, amount_paisa, type, commit, then write
    Correction_Records. A changed field gets confidence `high`, its unclear flag
    cleared and `edited` set; a value equal to the Current_Value is skipped
    (no audit, no correction).
    """
    row = load_row_for_update(db, page, row_id)
    _require_proposed(row)
    values = row_rules.validate_patch(_patch_mapping(patch), page.year)

    changes: list[tuple[str, Any, Any]] = []
    for name in _EDIT_ORDER:
        if name not in values:
            continue
        new = values[name]
        previous = getattr(row, f"{name}_current")
        if new == previous:
            continue  # unchanged: nothing is touched
        before = _snapshot(row)
        setattr(row, f"{name}_current", new)
        setattr(row, f"{name}_confidence", "high")
        setattr(row, f"{name}_unclear", False)
        setattr(row, f"{name}_edited", True)
        if name == "customer":
            row.customer_id = None
            row.link_status = "unresolved"
            db.flush()
            _rematch_and_auto_link(db, row)
        write_audit(
            db, "page_row.update", row.id, "page_row", "shopkeeper", before, _snapshot(row)
        )
        changes.append((name, previous, new))

    notices: list[Notice] = []
    if changes:
        inputs = _correction_inputs(page, row, changes)
        image_key = page.image_key
        db.commit()
        # Corrections come strictly after the edit is durable (Requirement 7).
        notices = _write_corrections(store, corrections, image_key, inputs)
        db.refresh(row)
    else:
        db.rollback()  # no-op edit: release the row lock, nothing to keep
    view = _read_model(db, page, row)
    return RowEditResponse(**view.model_dump(), notices=notices)


# --------------------------------------------------------------------------
# Reject and restore
# --------------------------------------------------------------------------
def reject_row(db: Session, page: Page, row_id: str) -> PageRowRead:
    """`proposed` -> `rejected`; no Entry; audit `page_row.reject`; recompute page."""
    row = load_row_for_update(db, page, row_id)
    _require_proposed(row)
    before = _snapshot(row)
    row.status = "rejected"
    write_audit(
        db, "page_row.reject", row.id, "page_row", "shopkeeper", before, _snapshot(row)
    )
    recompute_page_status(db, page)
    db.commit()
    return _read_model(db, page, row)


def restore_row(db: Session, page: Page, row_id: str) -> PageRowRead:
    """`rejected` -> `proposed`; audit `page_row.restore`; recompute page."""
    row = load_row_for_update(db, page, row_id)
    if row.status != "rejected":
        raise page_error(409, ErrorCode.ROW_NOT_REJECTED)
    before = _snapshot(row)
    row.status = "proposed"
    write_audit(
        db, "page_row.restore", row.id, "page_row", "shopkeeper", before, _snapshot(row)
    )
    recompute_page_status(db, page)
    db.commit()
    return _read_model(db, page, row)


# --------------------------------------------------------------------------
# Confirm and confirm-all
# --------------------------------------------------------------------------
def _error_code(exc: HTTPException) -> str:
    detail = exc.detail
    if isinstance(detail, dict):
        return str(detail.get("error_code") or detail.get("code") or ErrorCode.VALIDATION_ERROR)
    return str(ErrorCode.VALIDATION_ERROR)


def _confirm_locked(db: Session, page: Page, row: PageRow) -> None:
    """Create + confirm the Entry for a locked `proposed` row. Does not commit."""
    _require_proposed(row)
    missing = row_rules.missing_fields(row)
    if missing:
        raise page_error(422, ErrorCode.ROW_INCOMPLETE, missing_fields=missing)
    customer = _active_customer(db, row.customer_id)
    before = _snapshot(row)
    entry = create_entry_record(
        db,
        customer=customer,
        amount_paisa=row.amount_paisa_current,
        entry_type=row.type_current,
        entry_date=row.date_current,
        source=f"page:{page.id}:row{row.line_number}",
        notes=row.item_current,
        confidence_amount=row.amount_paisa_confidence,
        confidence_type=row.type_confidence,
        confidence_date=row.date_confidence,
        initial_status="proposed",
    )
    confirm_entry_record(db, entry)
    row.status = "confirmed"
    row.entry_id = entry.id
    db.flush()
    write_audit(
        db, "page_row.confirm", row.id, "page_row", "shopkeeper", before, _snapshot(row)
    )
    recompute_page_status(db, page)


def confirm_row(db: Session, page: Page, row_id: str) -> PageRowRead:
    """Confirm one `proposed` row in a single transaction (Requirements 3.17 to 3.22).

    Any ``HTTPException`` (including ``DUPLICATE_ENTRY`` after a flush) rolls
    everything back: the row stays `proposed`, no Entry, no audit record.
    """
    try:
        row = load_row_for_update(db, page, row_id)
        _confirm_locked(db, page, row)
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    return _read_model(db, page, row)


def confirm_all(
    db: Session, page: Page, acknowledge_total_mismatch: bool = False
) -> ConfirmAllResponse:
    """Confirm every Eligible_Row of the page, each in its own transaction.

    ``TOTAL_MISMATCH_UNACKNOWLEDGED`` (409) is raised first when the page
    arithmetic mismatches and the caller did not acknowledge it. Ineligible
    rows are skipped with their ``ineligible_reason``; a row whose confirm
    fails is rolled back and skipped with the failing error code. The loop
    always continues with the next row.
    """
    page_id = page.id
    if page.arithmetic_mismatch is True and acknowledge_total_mismatch is not True:
        raise page_error(409, ErrorCode.TOTAL_MISMATCH_UNACKNOWLEDGED)
    row_ids = list(
        db.scalars(
            select(PageRow.id)
            .where(PageRow.page_id == page_id, PageRow.status == "proposed")
            .order_by(PageRow.line_number)
        ).all()
    )
    confirmed: list[str] = []
    skipped: list[SkippedRow] = []
    for row_id in row_ids:
        try:
            row = load_row_for_update(db, page, row_id)  # fresh read each time
            if row.status != "proposed":
                db.rollback()
                continue
            reason = row_rules.ineligible_reason(row)
            if reason is not None:
                db.rollback()
                skipped.append(SkippedRow(row_id=row_id, reason=str(reason)))
                continue
            _confirm_locked(db, page, row)
            db.commit()
            confirmed.append(row_id)
        except HTTPException as exc:
            db.rollback()
            skipped.append(SkippedRow(row_id=row_id, reason=_error_code(exc)))
    return ConfirmAllResponse(
        confirmed=confirmed,
        skipped=skipped,
        confirmed_count=len(confirmed),
        skipped_count=len(skipped),
    )


# --------------------------------------------------------------------------
# Customer actions (no Correction_Record: the written text is not edited)
# --------------------------------------------------------------------------
def _maybe_save_alias(db: Session, row: PageRow, customer: Customer, save_alias: bool) -> bool:
    """Store the written text as an Alias when asked and not redundant.

    Skipped (returns False) when ``save_alias`` is false, the row has no written
    customer text, or the Name_Key of the text equals the Name_Key of the
    Customer's name or of one of its Aliases.
    """
    if not save_alias:
        return False
    text = (row.customer_current or "").strip()
    if not text:
        return False
    key = name_key(text)
    known = {name_key(customer.name), *(name_key(a.alias) for a in customer.aliases)}
    if key in known:
        return False
    create_alias_record(db, customer, text)
    return True


def _set_shopkeeper_link(db: Session, row: PageRow, customer_id: str) -> None:
    before = {"customer_id": row.customer_id, "link_status": row.link_status}
    row.customer_id = customer_id
    row.link_status = "shopkeeper"
    write_audit(
        db,
        "page_row.link_customer",
        row.id,
        "page_row",
        "shopkeeper",
        before,
        {"customer_id": row.customer_id, "link_status": row.link_status},
    )


def link_customer(
    db: Session, page: Page, row_id: str, customer_id: str, save_alias: bool = False
) -> CustomerActionResponse:
    """Link a `proposed` row to an existing Customer (link_status `shopkeeper`)."""
    row = load_row_for_update(db, page, row_id)
    _require_proposed(row)
    customer = _active_customer(db, customer_id)
    _set_shopkeeper_link(db, row, customer.id)
    alias_saved = _maybe_save_alias(db, row, customer, save_alias)
    db.commit()
    return CustomerActionResponse(
        row=_read_model(db, page, row),
        customer_id=customer.id,
        customer_created=False,
        alias_saved=alias_saved,
    )


def create_customer(
    db: Session,
    page: Page,
    row_id: str,
    name: str | None = None,
    save_alias: bool = False,
) -> CustomerActionResponse:
    """Create a Customer for a `proposed` row and link it (caller answers 201).

    ``name`` defaults to the New_Customer_Suggestion, i.e. the written text
    trimmed. A blank name with no written text gives `VALIDATION_ERROR` (422).
    """
    row = load_row_for_update(db, page, row_id)
    _require_proposed(row)
    chosen = name.strip() if isinstance(name, str) else ""
    if name is not None and not chosen:
        raise page_error(422, ErrorCode.VALIDATION_ERROR)  # Req 4.22
    if not chosen:
        suggestion = match(row.customer_current, CustomerDirectory.load(db)).suggestion
        chosen = suggestion.proposed_name if suggestion else (row.customer_current or "").strip()
    if not 1 <= len(chosen) <= _MAX_CUSTOMER_LENGTH:
        raise page_error(422, ErrorCode.VALIDATION_ERROR)
    customer = create_customer_record(db, chosen, "shopkeeper")
    _set_shopkeeper_link(db, row, customer.id)
    alias_saved = _maybe_save_alias(db, row, customer, save_alias)
    db.commit()
    return CustomerActionResponse(
        row=_read_model(db, page, row),
        customer_id=customer.id,
        customer_created=True,
        alias_saved=alias_saved,
    )
