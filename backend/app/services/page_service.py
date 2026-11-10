"""page_service: upload, read, persist rows, list pages.

Order of work for ``POST /pages`` (the router drives it):

1. ``parse_year`` / ``parse_page_number`` / ``inspect_upload`` (no side effects)
2. ``store_new_page`` then the caller commits (photo and ``pending_read`` Page
   are durable before any reader call)
3. ``begin_read`` claims ``pending_read -> reading`` and commits
4. ``run_read`` calls the Reader_Gateway with no transaction open
5. ``persist_success`` or ``persist_failure`` (each commits)

Nothing here creates an Entry, a Customer or changes a Balance. Functions do
not commit unless their docstring says so. Audit snapshots hold ids, codes and
values already stored in the database; no provider text is ever stored.
"""

from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date as _date
from typing import Any

from ghost_reader import ImageError, load_bundled_schema, prepare_image
from ghost_reader.models import Cell
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import MAX_AMOUNT_PAISA
from app.models._ids import new_id, utcnow
from app.models.page import Page
from app.models.page_row import PageRow
from app.schemas.page_review import PageRead, Paginated
from app.services.audit_writer import write_audit
from app.services.image_store import (
    ImageNotFoundError,
    ImageStore,
    image_info,
    image_key,
)
from app.services.messages import ErrorCode, page_error
from app.services.name_matcher import CustomerDirectory, match, should_auto_link
from app.services.reader_gateway import (
    IMAGE_ERROR_TABLE,
    UNKNOWN_IMAGE_ROW,
    ReaderGateway,
    ReadFailure,
    ReadSuccess,
)
from app.services.row_view import page_read_model, page_with_rows

__all__ = [
    "PreparedImage",
    "parse_year",
    "parse_page_number",
    "inspect_upload",
    "store_new_page",
    "begin_read",
    "run_read",
    "persist_success",
    "persist_failure",
    "list_pages",
    "get_page",
    "page_read_model",
    "page_with_rows",
]

logger = logging.getLogger(__name__)

SCHEMA_NAME = "khata"
MIN_YEAR = 1900
MAX_YEAR = 2100
ENTRY_TYPES = ("udhaar", "jama")
PAGE_STATUSES = ("queued", "reading", "pending_read", "ready_for_review", "reviewed")

_ASCII_INT = re.compile(r"^[0-9]+$")
_ISO_DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")

# ghost_reader column name -> PageRow field prefix
_COLUMN_TO_FIELD = (
    ("date", "date"),
    ("customer", "customer"),
    ("item", "item"),
    ("amount", "amount_paisa"),
    ("type", "type"),
)


# --------------------------------------------------------------------------
# Upload validation
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class PreparedImage:
    """Output of ``inspect_upload``: bytes to store and read, plus facts."""

    data: bytes  # prepare_image output (EXIF-upright JPEG, else unchanged)
    format: str  # jpeg | png | webp
    width: int
    height: int
    sha256: str  # digest of the bytes as uploaded


def _parse_int(raw: str | int | None, low: int, high: int | None) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, bool):
        return -1
    if isinstance(raw, int):
        value = raw
    else:
        text = raw.strip()
        if not _ASCII_INT.match(text):
            return -1
        value = int(text)
    if value < low or (high is not None and value > high):
        return -1
    return value


def parse_year(raw: str | int | None) -> int | None:
    """``None`` when absent; an int 1900..2100; else ``INVALID_YEAR`` (422)."""
    value = _parse_int(raw, MIN_YEAR, MAX_YEAR)
    if value == -1:
        raise page_error(422, ErrorCode.INVALID_YEAR)
    return value


def parse_page_number(raw: str | int | None) -> int | None:
    """``None`` when absent; an int >= 1; else ``INVALID_PAGE_NUMBER`` (422)."""
    value = _parse_int(raw, 1, None)
    if value == -1:
        raise page_error(422, ErrorCode.INVALID_PAGE_NUMBER)
    return value


def inspect_upload(data: bytes) -> PreparedImage:
    """Validate the bytes (empty, size, format, decode) and return what to store."""
    try:
        prepared = prepare_image(data)
    except ImageError as exc:
        row = IMAGE_ERROR_TABLE.get(exc.code, UNKNOWN_IMAGE_ROW)
        raise page_error(row.http_status, row.error_code) from None
    try:
        fmt, width, height = image_info(prepared)
    except ValueError:
        raise page_error(422, ErrorCode.IMAGE_UNDECODABLE) from None
    return PreparedImage(
        data=prepared,
        format=fmt,
        width=width,
        height=height,
        sha256=hashlib.sha256(data).hexdigest(),
    )


# --------------------------------------------------------------------------
# Queries
# --------------------------------------------------------------------------
def get_page(db: Session, page_id: str) -> Page:
    page = db.get(Page, page_id)
    if page is None:
        raise page_error(404, ErrorCode.PAGE_NOT_FOUND)
    return page


def list_pages(
    db: Session, *, status: str | None = None, limit: int = 50, offset: int = 0
) -> Paginated[PageRead]:
    """Pages newest first; ``status`` filters; the router validates the ranges."""
    base = select(Page)
    count = select(func.count()).select_from(Page)
    if status is not None:
        base = base.where(Page.status == status)
        count = count.where(Page.status == status)
    total = db.scalar(count) or 0
    pages = db.scalars(
        base.order_by(Page.created_at.desc(), Page.id.desc()).limit(limit).offset(offset)
    ).all()
    return Paginated[PageRead](
        items=[page_read_model(db, p) for p in pages],
        total=total,
        limit=limit,
        offset=offset,
    )


# --------------------------------------------------------------------------
# Upload
# --------------------------------------------------------------------------
def _page_snapshot(page: Page) -> dict[str, Any]:
    return {
        "page_id": page.id,
        "status": page.status,
        "page_number": page.page_number,
        "year": page.year,
        "import_batch_id": page.import_batch_id,
        "image_format": page.image_format,
    }


def store_new_page(
    db: Session,
    store: ImageStore,
    prepared: PreparedImage,
    *,
    year: int | None,
    page_number: int | None,
    batch_id: str | None = None,
    status: str = "pending_read",
    allow_duplicate: bool = False,
) -> Page:
    """Duplicate guard, save the image, insert the Page, write ``page.upload``.

    Flushes but does not commit; the caller commits. If anything fails after the
    file was saved, the file is deleted again.
    """
    if not allow_duplicate:
        existing = db.scalars(
            select(Page.id)
            .where(Page.image_sha256 == prepared.sha256)
            .order_by(Page.created_at, Page.id)
            .limit(1)
        ).first()
        if existing is not None:
            raise page_error(409, ErrorCode.PAGE_ALREADY_UPLOADED, page_id=existing)

    page_id = new_id()
    key = image_key(page_id, prepared.format)
    store.save(key, prepared.data)
    try:
        page = Page(
            id=page_id,
            status=status,
            page_number=page_number,
            year=year,
            import_batch_id=batch_id,
            image_key=key,
            image_format=prepared.format,
            image_sha256=prepared.sha256,
            fallback_used=False,
            models_tried=[],
            read_attempts=0,
            warnings=[],
        )
        db.add(page)
        db.flush()
        write_audit(
            db, "page.upload", page.id, "page", "shopkeeper", None, _page_snapshot(page)
        )
        db.flush()
    except BaseException:
        store.delete(key)
        raise
    return page


# --------------------------------------------------------------------------
# Read: claim, call, persist
# --------------------------------------------------------------------------
def begin_read(db: Session, page_id: str, expected: str | Sequence[str] = "pending_read") -> Page:
    """Atomically claim ``expected -> reading`` and commit the claim.

    The claim is one conditional UPDATE, so two concurrent requests cannot both
    win. Raises ``PAGE_NOT_FOUND`` (404), ``PAGE_ALREADY_READ`` (409) or
    ``PAGE_READ_IN_PROGRESS`` (409, Page is ``reading`` or ``queued``).
    """
    allowed = [expected] if isinstance(expected, str) else list(expected)
    result = db.execute(
        update(Page)
        .where(Page.id == page_id, Page.status.in_(allowed))
        .values(status="reading", reading_started_at=utcnow())
        .execution_options(synchronize_session=False)
    )
    if result.rowcount == 1:
        db.commit()
        page = db.get(Page, page_id, populate_existing=True)
        assert page is not None
        return page
    db.rollback()
    current = db.get(Page, page_id, populate_existing=True)
    if current is None:
        raise page_error(404, ErrorCode.PAGE_NOT_FOUND)
    if current.status in ("ready_for_review", "reviewed"):
        raise page_error(409, ErrorCode.PAGE_ALREADY_READ, page_id=page_id)
    raise page_error(409, ErrorCode.PAGE_READ_IN_PROGRESS, page_id=page_id)


def _revert_claim(db: Session, page_id: str, code: ErrorCode) -> None:
    """Put a ``reading`` Page back to ``pending_read`` in a fresh transaction."""
    try:
        db.rollback()
        db.execute(
            update(Page)
            .where(Page.id == page_id, Page.status == "reading")
            .values(status="pending_read", last_error_code=str(code), reading_started_at=None)
            .execution_options(synchronize_session=False)
        )
        db.commit()
    except Exception as exc:  # never mask the original error
        db.rollback()
        logger.error("could not reset page %s: %s", page_id, type(exc).__name__)


def run_read(
    db: Session, store: ImageStore, gateway: ReaderGateway, page: Page
) -> ReadSuccess | ReadFailure:
    """Load the stored image and call the gateway with no transaction open.

    Reader failures come back as ``ReadFailure``; a missing image file becomes a
    ``PAGE_IMAGE_MISSING`` failure. Any unexpected exception resets the Page to
    ``pending_read`` (``INTERNAL_ERROR``) and is re-raised.
    """
    page_id, key, year = page.id, page.image_key, page.year
    finished = False
    try:
        db.commit()  # nothing may stay open across the (slow) reader call
        try:
            image = store.load(key)
        except ImageNotFoundError:
            finished = True
            return ReadFailure(
                error_code=ErrorCode.PAGE_IMAGE_MISSING,
                http_status=404,
                retry_after_seconds=None,
                kind="image_missing",
                models_tried=[],
                attempts=0,
            )
        schema = load_bundled_schema(SCHEMA_NAME)
        outcome = gateway.read(image, schema, year)
        finished = True
        return outcome
    finally:
        if not finished:
            logger.error("read of page %s crashed unexpectedly", page_id)
            _revert_claim(db, page_id, ErrorCode.INTERNAL_ERROR)


# --------------------------------------------------------------------------
# Cell mapping
# --------------------------------------------------------------------------
def _valid_value(field: str, value: Any) -> bool:
    if field == "date":
        if not isinstance(value, str) or not _ISO_DATE.match(value):
            return False
        try:
            _date.fromisoformat(value)
        except ValueError:
            return False
        return True
    if field == "amount_paisa":
        return (
            isinstance(value, int)
            and not isinstance(value, bool)
            and 0 <= value <= MAX_AMOUNT_PAISA
        )
    if field == "type":
        return isinstance(value, str) and value in ENTRY_TYPES
    return isinstance(value, str) and value.strip() != ""  # customer, item


def _map_cell(field: str, cell: Cell | None) -> dict[str, Any]:
    """Row columns for one field. Anything odd becomes unclear; nothing is invented."""
    raw = cell.raw_text if cell is not None else None
    if cell is None or cell.unclear or not _valid_value(field, cell.value):
        return {
            f"{field}_ai": None,
            f"{field}_current": None,
            f"{field}_confidence": "low",
            f"{field}_unclear": True,
            f"{field}_raw": raw,
            f"{field}_edited": False,
        }
    return {
        f"{field}_ai": cell.value,
        f"{field}_current": cell.value,
        f"{field}_confidence": cell.confidence,
        f"{field}_unclear": False,
        f"{field}_raw": raw,
        f"{field}_edited": False,
    }


def _row_snapshot(row: PageRow) -> dict[str, Any]:
    return {
        "page_id": row.page_id,
        "line_number": row.line_number,
        "status": row.status,
        "date": row.date_current,
        "customer": row.customer_current,
        "item": row.item_current,
        "amount_paisa": row.amount_paisa_current,
        "type": row.type_current,
        "customer_id": row.customer_id,
        "link_status": row.link_status,
    }


# --------------------------------------------------------------------------
# Persist
# --------------------------------------------------------------------------
def persist_success(db: Session, page: Page, success: ReadSuccess) -> Page:
    """Create all rows, audits and page fields in ONE transaction and commit.

    On any error the session is rolled back, the claim goes back to
    ``pending_read`` in a fresh transaction, and the error is re-raised.
    """
    page_id = page.id
    try:
        current = db.get(Page, page_id, populate_existing=True)
        if current is None:
            raise page_error(404, ErrorCode.PAGE_NOT_FOUND)
        result = success.result
        directory = CustomerDirectory.load(db)
        rows: list[PageRow] = []
        for proposed in result.rows:
            values: dict[str, Any] = {}
            for column, field in _COLUMN_TO_FIELD:
                values.update(_map_cell(field, proposed.cells.get(column)))
            row = PageRow(
                id=new_id(),
                page_id=page_id,
                line_number=proposed.line_number,
                status="proposed",
                bbox_x_min=proposed.bbox.x_min,
                bbox_y_min=proposed.bbox.y_min,
                bbox_x_max=proposed.bbox.x_max,
                bbox_y_max=proposed.bbox.y_max,
                warnings=list(proposed.warnings),
                customer_id=None,
                link_status="unresolved",
                **values,
            )
            db.add(row)
            rows.append(row)
        db.flush()

        for row in rows:
            write_audit(
                db, "page_row.create", row.id, "page_row", "system", None, _row_snapshot(row)
            )
            if row.customer_current is None or row.customer_unclear:
                continue
            outcome = match(row.customer_current, directory)
            if should_auto_link(outcome):
                before = {"customer_id": None, "link_status": "unresolved"}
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

        arithmetic = result.arithmetic
        current.schema_name = result.schema_name
        current.model_used = success.model_used
        current.fallback_used = bool(success.fallback_used)
        current.models_tried = list(success.models_tried)
        current.read_attempts = (current.read_attempts or 0) + success.attempts
        current.last_error_code = None
        current.reading_started_at = None
        current.read_at = utcnow()
        current.warnings = list(result.warnings)
        current.written_total_paisa = arithmetic.written_total_paisa if arithmetic else None
        current.computed_total_paisa = arithmetic.computed_total_paisa if arithmetic else None
        current.difference_paisa = arithmetic.difference_paisa if arithmetic else None
        current.arithmetic_mismatch = arithmetic.mismatch if arithmetic else None
        current.excluded_row_count = arithmetic.excluded_row_count if arithmetic else None
        current.status = "ready_for_review" if rows else "reviewed"

        write_audit(
            db,
            "page.create",
            page_id,
            "page",
            "shopkeeper",
            {"status": "reading"},
            {
                "status": current.status,
                "schema_name": current.schema_name,
                "model_used": current.model_used,
                "fallback_used": current.fallback_used,
                "models_tried": list(current.models_tried),
                "read_attempts": current.read_attempts,
                "row_count": len(rows),
            },
        )
        db.commit()
        return current
    except BaseException:
        _revert_claim(db, page_id, ErrorCode.INTERNAL_ERROR)
        raise


def persist_failure(db: Session, page: Page, failure: ReadFailure) -> Page:
    """Return the Page to ``pending_read`` with the failure facts and commit.

    Stores ``last_error_code``, ``models_tried``, ``read_attempts += attempts``,
    ``fallback_used = False``, ``model_used = None`` and a ``page.read_failed``
    audit (actor ``system``). The photo is kept.
    """
    page_id = page.id
    db.rollback()
    current = db.get(Page, page_id, populate_existing=True)
    if current is None:
        raise page_error(404, ErrorCode.PAGE_NOT_FOUND)
    current.status = "pending_read"
    current.last_error_code = str(failure.error_code)
    current.models_tried = list(failure.models_tried)
    current.read_attempts = (current.read_attempts or 0) + failure.attempts
    current.fallback_used = False
    current.model_used = None
    current.reading_started_at = None
    write_audit(
        db,
        "page.read_failed",
        page_id,
        "page",
        "system",
        {"status": "reading"},
        {
            "status": "pending_read",
            "error_code": str(failure.error_code),
            "kind": failure.kind,
            "models_tried": list(failure.models_tried),
            "attempts": failure.attempts,
            "read_attempts": current.read_attempts,
        },
    )
    db.commit()
    return current
