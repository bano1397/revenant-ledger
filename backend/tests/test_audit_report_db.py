"""Database layer of services/audit_report.py (generate_for_batch)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select

from app.models import Customer, Entry
from app.models.audit_report import AuditReportRow
from app.models.import_batch import ImportBatch
from app.models.page import Page
from app.models.page_row import PageRow
from app.services.audit_report import generate_for_batch

T0 = datetime(2025, 1, 1, 12, 0, tzinfo=timezone.utc)


def _batch(db) -> ImportBatch:
    batch = ImportBatch(year=2024)
    db.add(batch)
    db.flush()
    return batch


def _page(db, batch, number, status="ready_for_review", written=None) -> Page:
    page = Page(
        status=status,
        page_number=number,
        import_batch_id=batch.id,
        image_key=f"k{number}.png",
        image_format="png",
        image_sha256=f"{number:064d}",
        model_used="m1" if status in ("ready_for_review", "reviewed") else None,
        written_total_paisa=written,
    )
    db.add(page)
    db.flush()
    return page


def _row(db, page, line, *, customer="Ali", day="2024-01-01", amount=1000,
         typ="udhaar", ai_amount="same", customer_id=None, status="proposed") -> PageRow:
    row = PageRow(
        page_id=page.id,
        line_number=line,
        status=status,
        date_current=day,
        date_ai=day,
        customer_current=customer,
        customer_ai=customer,
        amount_paisa_current=amount,
        amount_paisa_ai=amount if ai_amount == "same" else ai_amount,
        type_current=typ,
        type_ai=typ,
        item_confidence="high",
        item_unclear=False,
        date_confidence="high",
        date_unclear=False,
        customer_confidence="high",
        customer_unclear=False,
        amount_paisa_confidence="high",
        amount_paisa_unclear=False,
        type_confidence="high",
        type_unclear=False,
        bbox_x_min=0.0,
        bbox_y_min=0.0,
        bbox_x_max=1.0,
        bbox_y_max=1.0,
        customer_id=customer_id,
    )
    db.add(row)
    db.flush()
    return row


def test_totals_gap_and_duplicate_are_stored(db):
    batch = _batch(db)
    p1 = _page(db, batch, 1, written=3000)
    p2 = _page(db, batch, 2)
    _row(db, p1, 1, customer="Ali", day="2024-01-01", amount=1000)
    _row(db, p1, 2, customer="Ali", day="2024-01-01", amount=1000)
    _row(db, p2, 1, customer="Bilal", day="2024-06-01", amount=500, typ="jama")

    reports = generate_for_batch(db, batch, None, lambda: T0)
    by_page = {r.page_id: r for r in reports}

    r1 = by_page[p1.id]
    assert r1.revision == 1
    assert r1.reference_date == "2024-06-01"
    assert r1.totals_status == "mismatch"
    assert r1.model_used == "m1"
    assert r1.payload["totals"]["difference_paisa"] == 1000
    assert isinstance(r1.payload["totals"]["computed_total_paisa"], int)
    gap = r1.payload["suspicious_gaps"][0]
    assert gap["customer_key"] == "name:ali" and gap["outstanding_paisa"] == 2000
    assert gap["display_name"] == "Ali" and gap["customer_id"] is None
    assert len(r1.payload["duplicate_lines"][0]["occurrences"]) == 2
    assert by_page[p2.id].payload["duplicate_lines"] == []


def test_regenerate_bumps_revision_and_keeps_one_row_per_page(db):
    batch = _batch(db)
    page = _page(db, batch, 1)
    _row(db, page, 1)
    generate_for_batch(db, batch, None, lambda: T0)
    later = T0 + timedelta(hours=1)
    reports = generate_for_batch(db, batch, date(2024, 3, 1), lambda: later)
    assert [r.revision for r in reports] == [2]
    assert reports[0].reference_date == "2024-03-01"
    assert reports[0].generated_at == later
    assert db.scalar(select(func.count()).select_from(AuditReportRow)) == 1


def test_unread_pages_are_not_read_and_linked_customer_key(db):
    batch = _batch(db)
    queued = _page(db, batch, 1, status="queued")
    read = _page(db, batch, 2)
    customer = Customer(name="Ali Khan")
    db.add(customer)
    db.flush()
    _row(db, read, 1, customer="whatever", customer_id=customer.id,
         day="2024-01-01", amount=700)

    reports = {r.page_id: r for r in generate_for_batch(db, batch, None, lambda: T0)}
    assert reports[queued.id].totals_status == "not_read"
    assert reports[queued.id].model_used is None
    gap = reports[read.id].payload["suspicious_gaps"]
    assert gap == []  # reference date is the row's own date, so no gap
    later = generate_for_batch(db, batch, date(2024, 12, 31), lambda: T0)
    gap = {r.page_id: r for r in later}[read.id].payload["suspicious_gaps"][0]
    assert gap["customer_key"] == customer.id
    assert gap["customer_id"] == customer.id
    assert gap["display_name"] == "Ali Khan"


def test_exact_live_match_uses_customer_id(db):
    batch = _batch(db)
    page = _page(db, batch, 1)
    customer = Customer(name="Ali")
    db.add(customer)
    db.flush()
    _row(db, page, 1, customer="  ALI ", day="2024-01-01")
    report = generate_for_batch(db, batch, date(2024, 6, 1), lambda: T0)[0]
    assert report.payload["suspicious_gaps"][0]["customer_key"] == customer.id


def test_writes_only_audit_reports(db):
    batch = _batch(db)
    page = _page(db, batch, 1)
    row = _row(db, page, 1)
    generate_for_batch(db, batch, None, lambda: T0)
    db.refresh(row)
    assert row.status == "proposed" and row.entry_id is None
    assert db.scalar(select(func.count()).select_from(Entry)) == 0
    assert generate_for_batch(db, _batch(db), None, lambda: T0) == []
