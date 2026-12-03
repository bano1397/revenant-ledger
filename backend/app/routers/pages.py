"""Pages API (upload, read, list, get, image, row crop).

Review endpoints (rows list, edit, confirm, ...) are added in a later task.
All handlers are plain ``def`` so FastAPI runs them in the worker threadpool.
The image directory is never mounted as static files; photos leave only
through the two image endpoints below.
"""
from __future__ import annotations

from typing import Annotated, get_args

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import MAX_IMAGE_BYTES
from app.database import get_db
from app.dependencies import (
    Pagination,
    get_corrections_logger,
    get_gateway,
    get_image_store,
    get_pagination,
)
from app.models.audit_report import AuditReportRow
from app.rate_limit import enforce_reader_rate_limit
from app.models.page import Page
from app.models.page_row import PageRow
from app.schemas.imports import AuditReportRead
from app.schemas.page_review import (
    ConfirmAllRequest,
    ConfirmAllResponse,
    CustomerActionBody,
    CustomerActionResponse,
    LinkCustomerBody,
    PageRead,
    PageRowRead,
    PageStatus,
    PageWithRows,
    Paginated,
    RowEditResponse,
    RowPatch,
)
from app.services import audit_report, page_service, row_service
from app.services.corrections_logger import CorrectionsLogger
from app.services.cropping import render_crop
from app.services.image_store import ImageNotFoundError, ImageStore
from app.services.messages import ErrorCode, page_error
from app.services.name_matcher import CustomerDirectory, MatchResult, match
from app.services.reader_gateway import ReaderGateway, ReadFailure
from app.services.row_view import ROW_STATUSES, row_read_model

router = APIRouter(prefix="/pages", tags=["pages"])

_PAGE_STATUSES = frozenset(get_args(PageStatus))
_MEDIA_TYPES = {"jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
_IMAGE_HEADERS = {
    "Cache-Control": "private, no-store",
    "X-Content-Type-Options": "nosniff",
}


def _blank_to_none(raw: str | None) -> str | None:
    """Empty (or whitespace-only) form fields count as absent."""
    if raw is None or not raw.strip():
        return None
    return raw


def _read_upload(file: UploadFile | None) -> bytes:
    """Read at most MAX_IMAGE_BYTES + 1 bytes so oversize bodies are rejected."""
    if file is None:
        raise page_error(422, ErrorCode.MISSING_REQUIRED_FIELD)
    data = file.file.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise page_error(
            413, ErrorCode.IMAGE_TOO_LARGE, max_mb=MAX_IMAGE_BYTES // (1024 * 1024)
        )
    return data


def _raise_read_failure(failure: ReadFailure, page_id: str) -> None:
    headers = (
        {"Retry-After": str(failure.retry_after_seconds)}
        if failure.retry_after_seconds is not None
        else None
    )
    raise page_error(
        failure.http_status,
        failure.error_code,
        page_id=page_id,
        retry_after_seconds=failure.retry_after_seconds,
        headers=headers,
    )


def _claim_and_read(
    db: Session,
    store: ImageStore,
    gateway: ReaderGateway,
    page_id: str,
) -> PageWithRows:
    page = page_service.begin_read(db, page_id)
    outcome = page_service.run_read(db, store, gateway, page)
    if isinstance(outcome, ReadFailure):
        page_service.persist_failure(db, page, outcome)
        _raise_read_failure(outcome, page_id)
    page = page_service.persist_success(db, page, outcome)  # type: ignore[arg-type]
    return page_service.page_with_rows(db, page)


def _load_image(store: ImageStore, page: Page) -> bytes:
    try:
        return store.load(page.image_key)
    except ImageNotFoundError:
        raise page_error(404, ErrorCode.PAGE_IMAGE_MISSING, page_id=page.id) from None


@router.post(
    "",
    status_code=201,
    response_model=PageWithRows,
    dependencies=[Depends(enforce_reader_rate_limit)],
)
def upload_page(
    db: Annotated[Session, Depends(get_db)],
    store: Annotated[ImageStore, Depends(get_image_store)],
    gateway: Annotated[ReaderGateway, Depends(get_gateway)],
    file: Annotated[UploadFile | None, File()] = None,
    year: Annotated[str | None, Form()] = None,
    page_number: Annotated[str | None, Form()] = None,
    allow_duplicate: Annotated[str | None, Form()] = None,
) -> PageWithRows:
    parsed_year = page_service.parse_year(_blank_to_none(year))
    parsed_number = page_service.parse_page_number(_blank_to_none(page_number))
    allow = (allow_duplicate or "").strip().lower() == "true"
    prepared = page_service.inspect_upload(_read_upload(file))
    try:
        page = page_service.store_new_page(
            db,
            store,
            prepared,
            year=parsed_year,
            page_number=parsed_number,
            allow_duplicate=allow,
        )
        db.commit()
    except BaseException:
        db.rollback()
        raise
    return _claim_and_read(db, store, gateway, page.id)


@router.get("", response_model=Paginated[PageRead])
def list_pages(
    db: Annotated[Session, Depends(get_db)],
    paging: Annotated[Pagination, Depends(get_pagination)],
    status: Annotated[str | None, Query()] = None,
) -> Paginated[PageRead]:
    status = _blank_to_none(status)
    if status is not None and status not in _PAGE_STATUSES:
        raise page_error(422, ErrorCode.VALIDATION_ERROR)
    return page_service.list_pages(
        db, status=status, limit=paging.limit, offset=paging.offset
    )


@router.get("/{page_id}", response_model=PageRead)
def get_page(page_id: str, db: Annotated[Session, Depends(get_db)]) -> PageRead:
    page = page_service.get_page(db, page_id)
    return page_service.page_read_model(db, page)


@router.post(
    "/{page_id}/read",
    response_model=PageWithRows,
    dependencies=[Depends(enforce_reader_rate_limit)],
)
def read_page(
    page_id: str,
    db: Annotated[Session, Depends(get_db)],
    store: Annotated[ImageStore, Depends(get_image_store)],
    gateway: Annotated[ReaderGateway, Depends(get_gateway)],
) -> PageWithRows:
    return _claim_and_read(db, store, gateway, page_id)


@router.get("/{page_id}/audit-report", response_model=AuditReportRead)
def get_page_audit_report(
    page_id: str, db: Annotated[Session, Depends(get_db)]
) -> AuditReportRead:
    page = page_service.get_page(db, page_id)
    record = db.scalars(
        select(AuditReportRow).where(AuditReportRow.page_id == page.id)
    ).first()
    if record is None:
        raise page_error(409, ErrorCode.REPORT_NOT_AVAILABLE, page_id=page.id)
    return audit_report.report_read_model(record, page.page_number)


@router.get("/{page_id}/image")
def get_page_image(
    page_id: str,
    db: Annotated[Session, Depends(get_db)],
    store: Annotated[ImageStore, Depends(get_image_store)],
) -> Response:
    page = page_service.get_page(db, page_id)
    data = _load_image(store, page)
    return Response(
        content=data,
        media_type=_MEDIA_TYPES.get(page.image_format, "application/octet-stream"),
        headers=_IMAGE_HEADERS,
    )


# --------------------------------------------------------------------------
# Review endpoints: rows, edit, confirm, reject, restore, customer, confirm-all
# --------------------------------------------------------------------------
def _find_row(db: Session, page: Page, row_id: str) -> PageRow:
    row = db.scalars(
        select(PageRow).where(PageRow.id == row_id, PageRow.page_id == page.id)
    ).first()
    if row is None:
        raise page_error(404, ErrorCode.ROW_NOT_FOUND)
    return row


@router.get("/{page_id}/rows", response_model=Paginated[PageRowRead])
def list_rows(
    page_id: str,
    db: Annotated[Session, Depends(get_db)],
    paging: Annotated[Pagination, Depends(get_pagination)],
    status: Annotated[str | None, Query()] = None,
) -> Paginated[PageRowRead]:
    page = page_service.get_page(db, page_id)
    status = _blank_to_none(status)
    if status is not None and status not in ROW_STATUSES:
        raise page_error(422, ErrorCode.VALIDATION_ERROR)
    conditions = [PageRow.page_id == page.id]
    if status is not None:
        conditions.append(PageRow.status == status)
    total = db.scalar(select(func.count()).select_from(PageRow).where(*conditions)) or 0
    rows = db.scalars(
        select(PageRow)
        .where(*conditions)
        .order_by(PageRow.line_number)
        .limit(paging.limit)
        .offset(paging.offset)
    ).all()
    directory = CustomerDirectory.load(db)
    return Paginated[PageRowRead](
        items=[row_read_model(db, page, row, directory) for row in rows],
        total=total,
        limit=paging.limit,
        offset=paging.offset,
    )


@router.get("/{page_id}/rows/{row_id}", response_model=PageRowRead)
def get_row(
    page_id: str, row_id: str, db: Annotated[Session, Depends(get_db)]
) -> PageRowRead:
    page = page_service.get_page(db, page_id)
    row = _find_row(db, page, row_id)
    return row_read_model(db, page, row, CustomerDirectory.load(db))


@router.patch("/{page_id}/rows/{row_id}", response_model=RowEditResponse)
def patch_row(
    page_id: str,
    row_id: str,
    patch: RowPatch,
    db: Annotated[Session, Depends(get_db)],
    store: Annotated[ImageStore, Depends(get_image_store)],
    corrections: Annotated[CorrectionsLogger, Depends(get_corrections_logger)],
) -> RowEditResponse:
    page = page_service.get_page(db, page_id)
    try:
        return row_service.edit_row(db, page, row_id, patch, corrections, store)
    except HTTPException:
        db.rollback()
        raise


@router.post("/{page_id}/rows/{row_id}/confirm", response_model=PageRowRead)
def confirm_row(
    page_id: str, row_id: str, db: Annotated[Session, Depends(get_db)]
) -> PageRowRead:
    page = page_service.get_page(db, page_id)
    try:
        return row_service.confirm_row(db, page, row_id)
    except HTTPException:
        db.rollback()
        raise


@router.post("/{page_id}/rows/{row_id}/reject", response_model=PageRowRead)
def reject_row(
    page_id: str, row_id: str, db: Annotated[Session, Depends(get_db)]
) -> PageRowRead:
    page = page_service.get_page(db, page_id)
    try:
        return row_service.reject_row(db, page, row_id)
    except HTTPException:
        db.rollback()
        raise


@router.post("/{page_id}/rows/{row_id}/restore", response_model=PageRowRead)
def restore_row(
    page_id: str, row_id: str, db: Annotated[Session, Depends(get_db)]
) -> PageRowRead:
    page = page_service.get_page(db, page_id)
    try:
        return row_service.restore_row(db, page, row_id)
    except HTTPException:
        db.rollback()
        raise


@router.get("/{page_id}/rows/{row_id}/customer-matches", response_model=MatchResult)
def row_customer_matches(
    page_id: str, row_id: str, db: Annotated[Session, Depends(get_db)]
) -> MatchResult:
    page = page_service.get_page(db, page_id)
    row = _find_row(db, page, row_id)
    return match(row.customer_current, CustomerDirectory.load(db))


@router.post(
    "/{page_id}/rows/{row_id}/customer", response_model=CustomerActionResponse
)
def customer_action(
    page_id: str,
    row_id: str,
    body: CustomerActionBody,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> CustomerActionResponse:
    page = page_service.get_page(db, page_id)
    try:
        if isinstance(body, LinkCustomerBody):
            return row_service.link_customer(
                db, page, row_id, body.customer_id, body.save_alias
            )
        result = row_service.create_customer(
            db, page, row_id, body.name, body.save_alias
        )
    except HTTPException:
        db.rollback()
        raise
    response.status_code = 201
    return result


@router.post("/{page_id}/confirm-all", response_model=ConfirmAllResponse)
def confirm_all(
    page_id: str,
    db: Annotated[Session, Depends(get_db)],
    body: ConfirmAllRequest | None = None,
) -> ConfirmAllResponse:
    page = page_service.get_page(db, page_id)
    acknowledge = body.acknowledge_total_mismatch if body is not None else False
    try:
        return row_service.confirm_all(db, page, acknowledge)
    except HTTPException:
        db.rollback()
        raise


@router.get("/{page_id}/rows/{row_id}/crop")
def get_row_crop(
    page_id: str,
    row_id: str,
    db: Annotated[Session, Depends(get_db)],
    store: Annotated[ImageStore, Depends(get_image_store)],
) -> Response:
    page = page_service.get_page(db, page_id)
    row = db.scalars(
        select(PageRow).where(PageRow.id == row_id, PageRow.page_id == page.id)
    ).first()
    if row is None:
        raise page_error(404, ErrorCode.ROW_NOT_FOUND)
    data = _load_image(store, page)
    bbox = (row.bbox_x_min, row.bbox_y_min, row.bbox_x_max, row.bbox_y_max)
    crop = render_crop(data, bbox)
    return Response(content=crop.png, media_type="image/png", headers=_IMAGE_HEADERS)
