"""Unit tests for ``app.schemas.imports`` (Requirements 5.12, 6.6, 6.7, 6.13, 6.16)."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.schemas.imports import (
    AuditReportRead,
    DuplicateRead,
    ImportRead,
    RegenerateReportsResponse,
    RejectedFile,
    TotalsRead,
)


def _totals(**kw):
    base = dict(
        written_total_paisa=None,
        computed_total_paisa=None,
        difference_paisa=None,
        excluded_row_count=None,
        status="not_read",
    )
    base.update(kw)
    return TotalsRead(**base)


def test_import_read_round_trip_with_rejected_files():
    imp = ImportRead(
        import_id="i1",
        status="completed_with_errors",
        year=2024,
        created_at=datetime.now(timezone.utc),
        counts={"queued": 1, "ready_for_review": 2},
        pages=[{"page_id": "p1", "page_number": 1, "status": "queued", "last_error_code": None}],
        rejected_files=[RejectedFile(position=2, error_code="UNSUPPORTED_IMAGE_TYPE")],
    )
    dumped = imp.model_dump(mode="json")
    assert dumped["rejected_files"] == [
        {"position": 2, "error_code": "UNSUPPORTED_IMAGE_TYPE", "page_id": None}
    ]
    assert dumped["counts"] == {"queued": 1, "ready_for_review": 2}


def test_import_read_rejects_unknown_status():
    with pytest.raises(ValidationError):
        ImportRead(
            import_id="i1", status="done", year=None,
            created_at=datetime.now(timezone.utc), counts={}, pages=[], rejected_files=[],
        )


def test_money_fields_reject_decimals_in_strict_json():
    with pytest.raises(ValidationError):
        DuplicateRead.model_validate_json(
            '{"customer_key":"ali","amount_paisa":10.5,"type":"udhaar",'
            '"date":"2024-11-05","occurrences":[]}'
        )
    with pytest.raises(ValidationError):
        _totals(difference_paisa=1.5)


def test_audit_report_shape_and_regenerate_response():
    report = AuditReportRead(
        page_id="p1", page_number=None, import_id="i1", revision=1,
        generated_at=datetime.now(timezone.utc), reference_date=None, model_used=None,
        totals=_totals(), suspicious_gaps=[], duplicate_lines=[],
    )
    assert set(report.model_dump()) == {
        "page_id", "page_number", "import_id", "revision", "generated_at",
        "reference_date", "model_used", "totals", "suspicious_gaps", "duplicate_lines",
    }
    resp = RegenerateReportsResponse(import_id="i1", reference_date="2025-01-01", reports=[report])
    assert resp.reports[0].totals.status == "not_read"
