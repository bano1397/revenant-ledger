"""Pydantic response models for old-register imports and audit reports.

Money fields are always ``int`` (paisa); nothing here is a float.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.page_review import PageStatus

__all__ = [
    "RejectedFile",
    "ImportPageRead",
    "ImportRead",
    "GapRead",
    "OccurrenceRead",
    "DuplicateRead",
    "TotalsRead",
    "AuditReportRead",
    "RegenerateReportsResponse",
]

ImportStatus = Literal["processing", "completed", "completed_with_errors"]
TotalsStatus = Literal["match", "mismatch", "no_written_total", "not_read"]


class RejectedFile(BaseModel):
    position: int
    error_code: str
    page_id: str | None = None


class ImportPageRead(BaseModel):
    page_id: str
    page_number: int
    status: PageStatus
    last_error_code: str | None = None


class ImportRead(BaseModel):
    import_id: str
    status: ImportStatus
    year: int | None
    created_at: datetime
    counts: dict[PageStatus, int]
    pages: list[ImportPageRead]
    rejected_files: list[RejectedFile]


class GapRead(BaseModel):
    customer_key: str
    display_name: str
    customer_id: str | None
    gap_days: int
    last_jama_date: str | None
    outstanding_paisa: int


class OccurrenceRead(BaseModel):
    page_id: str
    page_number: int | None
    line_number: int
    row_id: str


class DuplicateRead(BaseModel):
    customer_key: str
    amount_paisa: int
    type: Literal["udhaar", "jama"]
    date: str
    occurrences: list[OccurrenceRead]


class TotalsRead(BaseModel):
    written_total_paisa: int | None
    computed_total_paisa: int | None
    difference_paisa: int | None
    excluded_row_count: int | None
    status: TotalsStatus


class AuditReportRead(BaseModel):
    page_id: str
    page_number: int | None
    import_id: str
    revision: int
    generated_at: datetime
    reference_date: str | None
    model_used: str | None
    totals: TotalsRead
    suspicious_gaps: list[GapRead]
    duplicate_lines: list[DuplicateRead]


class RegenerateReportsResponse(BaseModel):
    import_id: str
    reference_date: str | None
    reports: list[AuditReportRead]
