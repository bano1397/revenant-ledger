"""Imports API: old-register batches and their audit reports.

Handlers are plain ``def`` so FastAPI runs them in the worker threadpool. The
upload answers 202 right away; the runner is kicked after the response is sent.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, datetime
from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Query,
    Response,
    UploadFile,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.page import Page
from app.rate_limit import enforce_reader_rate_limit
from app.dependencies import get_clock, get_image_store, get_import_runner
from app.schemas.imports import ImportRead, RegenerateReportsResponse
from app.services import audit_report, import_service, page_service
from app.services.image_store import ImageStore
from app.services.import_service import ImportRunner
from app.services.messages import ErrorCode, page_error

router = APIRouter(prefix="/imports", tags=["imports"])

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _parse_reference_date(raw: str | None) -> date | None:
    """Blank means absent; anything else must be a real ISO calendar date."""
    if raw is None or not raw.strip():
        return None
    text = raw.strip()
    if not _ISO_DATE.fullmatch(text):
        raise page_error(422, ErrorCode.INVALID_DATE_FORMAT)
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise page_error(422, ErrorCode.INVALID_DATE_FORMAT) from None


@router.post(
    "",
    status_code=202,
    response_model=ImportRead,
    dependencies=[Depends(enforce_reader_rate_limit)],
)
def create_import(
    background: BackgroundTasks,
    db: Annotated[Session, Depends(get_db)],
    store: Annotated[ImageStore, Depends(get_image_store)],
    runner: Annotated[ImportRunner, Depends(get_import_runner)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
    files: Annotated[list[UploadFile] | None, File()] = None,
    year: Annotated[str | None, Form()] = None,
) -> ImportRead:
    raw_year = year if year is not None and year.strip() else None
    parsed_year = page_service.parse_year(raw_year)
    created = import_service.create_batch(db, store, files, parsed_year, clock)
    result = import_service.import_read_model(db, created.batch)
    background.add_task(runner.kick)
    return result


@router.get("/{import_id}", response_model=ImportRead)
def get_import(
    import_id: str, db: Annotated[Session, Depends(get_db)]
) -> ImportRead:
    return import_service.get_import(db, import_id)


@router.post(
    "/{import_id}/resume",
    response_model=ImportRead,
    dependencies=[Depends(enforce_reader_rate_limit)],
)
def resume_import(
    import_id: str,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    runner: Annotated[ImportRunner, Depends(get_import_runner)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
) -> ImportRead:
    result = import_service.resume(db, import_id, clock, runner)
    response.status_code = result.status_code
    return result.read


@router.post("/{import_id}/audit-reports", response_model=RegenerateReportsResponse)
def regenerate_audit_reports(
    import_id: str,
    db: Annotated[Session, Depends(get_db)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
    reference_date: Annotated[str | None, Query()] = None,
) -> RegenerateReportsResponse:
    reference = _parse_reference_date(reference_date)
    batch = import_service.get_batch(db, import_id)
    try:
        records = audit_report.generate_for_batch(db, batch, reference, clock)
        db.commit()
    except BaseException:
        db.rollback()
        raise
    number_of = dict(
        db.execute(
            select(Page.id, Page.page_number).where(Page.import_batch_id == batch.id)
        ).all()
    )
    reports = [
        audit_report.report_read_model(r, number_of.get(r.page_id)) for r in records
    ]
    return RegenerateReportsResponse(
        import_id=batch.id,
        reference_date=reports[0].reference_date if reports else None,
        reports=reports,
    )
