"""Model tests for the page-review tables (defaults, round trip, constraints)."""
import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app.models import (
    AuditReportRow,
    Customer,
    Entry,
    ImportBatch,
    Page,
    PageRow,
)

_FIELDS = ("date", "customer", "item", "amount_paisa", "type")


def make_page(**overrides) -> Page:
    values = dict(
        image_key="p.jpg", image_format="jpeg", image_sha256="a" * 64
    )
    values.update(overrides)
    return Page(**values)


def make_row(page_id: str, line_number: int = 1, **overrides) -> PageRow:
    values = dict(
        page_id=page_id,
        line_number=line_number,
        bbox_x_min=0.0,
        bbox_y_min=0.1,
        bbox_x_max=1.0,
        bbox_y_max=0.2,
    )
    for field in _FIELDS:
        values[f"{field}_confidence"] = "high"
        values[f"{field}_unclear"] = False
    values.update(overrides)
    return PageRow(**values)


def saved_page(db, **overrides) -> Page:
    page = make_page(**overrides)
    db.add(page)
    db.commit()
    return page


def assert_rejected(db, obj) -> None:
    db.add(obj)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_page_defaults(db):
    page = saved_page(db)
    assert page.id
    assert page.status == "pending_read"
    assert page.fallback_used is False
    assert page.models_tried == []
    assert page.warnings == []
    assert page.read_attempts == 0
    assert page.created_at is not None and page.updated_at is not None
    assert page.written_total_paisa is None


def test_row_defaults(db):
    page = saved_page(db)
    row = make_row(page.id)
    db.add(row)
    db.commit()
    assert row.status == "proposed"
    assert row.link_status == "unresolved"
    assert row.warnings == []
    assert row.customer_id is None and row.entry_id is None
    for field in _FIELDS:
        assert getattr(row, f"{field}_edited") is False


def test_import_batch_defaults(db):
    batch = ImportBatch()
    db.add(batch)
    db.commit()
    assert batch.id
    assert batch.submitted_count == 0
    assert batch.rejected_files == []


def test_page_with_rows_round_trip(db):
    batch = ImportBatch(year=2024, submitted_count=1)
    db.add(batch)
    db.flush()
    page = make_page(import_batch_id=batch.id, page_number=3, year=2024)
    db.add(page)
    db.flush()
    db.add(
        make_row(
            page.id,
            2,
            amount_paisa_ai=150050,
            amount_paisa_current=150050,
            customer_ai="علی",
            customer_current="علی",
            date_ai="2024-11-05",
            type_ai="udhaar",
            bbox_x_min=0.25,
        )
    )
    db.add(make_row(page.id, 1))
    db.commit()
    db.expire_all()

    loaded = db.get(Page, page.id)
    assert loaded.batch.id == batch.id
    assert [r.line_number for r in loaded.rows] == [1, 2]
    row = loaded.rows[1]
    assert row.customer_ai == "علی"
    assert row.date_ai == "2024-11-05"
    assert row.bbox_x_min == 0.25
    assert batch.pages[0].id == page.id


def test_amount_paisa_columns_are_integers(db):
    page = saved_page(db, written_total_paisa=1234500, computed_total_paisa=1000)
    db.add(make_row(page.id, amount_paisa_ai=99, amount_paisa_current=99))
    db.commit()
    db.expire_all()
    loaded = db.get(Page, page.id)
    assert type(loaded.written_total_paisa) is int
    assert type(loaded.computed_total_paisa) is int
    assert type(loaded.rows[0].amount_paisa_ai) is int
    assert type(loaded.rows[0].amount_paisa_current) is int


def test_bad_page_status_rejected(db):
    assert_rejected(db, make_page(status="bogus"))


def test_page_number_zero_rejected(db):
    assert_rejected(db, make_page(page_number=0))


@pytest.mark.parametrize("year", [1899, 2101])
def test_page_year_out_of_range_rejected(db, year):
    assert_rejected(db, make_page(year=year))


@pytest.mark.parametrize("year", [1900, 2100])
def test_page_year_boundaries_accepted(db, year):
    assert saved_page(db, year=year).year == year


def test_duplicate_page_line_rejected(db):
    page = saved_page(db)
    db.add(make_row(page.id, 1))
    db.commit()
    assert_rejected(db, make_row(page.id, 1))


def test_line_number_zero_rejected(db):
    page = saved_page(db)
    assert_rejected(db, make_row(page.id, 0))


def test_bad_row_status_rejected(db):
    page = saved_page(db)
    assert_rejected(db, make_row(page.id, status="bogus"))


def test_bad_link_status_rejected(db):
    page = saved_page(db)
    assert_rejected(db, make_row(page.id, link_status="bogus"))


def test_negative_amount_rejected(db):
    page = saved_page(db)
    assert_rejected(db, make_row(page.id, amount_paisa_current=-1))


@pytest.mark.parametrize("field", _FIELDS)
def test_bad_confidence_value_rejected(db, field):
    page = saved_page(db)
    assert_rejected(db, make_row(page.id, **{f"{field}_confidence": "certain"}))


def test_two_rows_with_one_entry_id_rejected(db):
    customer = Customer(name="Ali")
    db.add(customer)
    db.flush()
    entry = Entry(
        customer_id=customer.id,
        amount_paisa=100,
        entry_type="udhaar",
        entry_date="2024-11-05",
        source="page:x:row1",
    )
    db.add(entry)
    page = saved_page(db)
    db.add(make_row(page.id, 1, entry_id=entry.id))
    db.commit()
    assert_rejected(db, make_row(page.id, 2, entry_id=entry.id))


def test_rows_without_entry_id_may_repeat_null(db):
    page = saved_page(db)
    db.add_all([make_row(page.id, 1), make_row(page.id, 2)])
    db.commit()
    assert len(db.get(Page, page.id).rows) == 2


def test_audit_report_page_id_unique(db):
    batch = ImportBatch()
    db.add(batch)
    page = saved_page(db, import_batch_id=batch.id)

    def report() -> AuditReportRow:
        from datetime import datetime, timezone

        return AuditReportRow(
            page_id=page.id,
            import_batch_id=batch.id,
            generated_at=datetime.now(timezone.utc),
            totals_status="match",
            payload={"totals": {"difference_paisa": 0}},
        )

    first = report()
    db.add(first)
    db.commit()
    assert first.revision == 1
    assert first.payload == {"totals": {"difference_paisa": 0}}
    assert_rejected(db, report())


def test_image_sha256_not_unique(db):
    saved_page(db, image_sha256="b" * 64)
    saved_page(db, image_sha256="b" * 64)
    assert db.query(Page).count() == 2
    indexes = {i["name"]: i for i in inspect(db.get_bind()).get_indexes("pages")}
    assert not indexes["ix_pages_image_sha256"]["unique"]
