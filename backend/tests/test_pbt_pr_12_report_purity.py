"""PBT-PR-12 / Property 22: Audit_Report generation is pure and deterministic.

**Validates: Requirements 6.4, 6.17, 6.18, 6.19**
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import select

from app.database import Base
from app.models import Customer, Entry
from app.models.import_batch import ImportBatch
from app.models.page import Page
from app.models.page_row import PageRow
from app.services.audit_report import generate_for_batch

T0 = datetime(2025, 1, 1, 12, 0, tzinfo=timezone.utc)
NAMES = ["Ali", "Bilal", "Sara"]

row_st = st.fixed_dictionaries(
    {
        "customer": st.sampled_from(NAMES),
        "day": st.sampled_from(["2023-01-05", "2024-01-01", "2024-02-01", "2024-06-01"]),
        "amount": st.sampled_from([500, 1000, 2500]),
        "type": st.sampled_from(["udhaar", "jama"]),
        "status": st.sampled_from(["proposed", "rejected"]),
        "linked": st.booleans(),
    }
)
pages_st = st.lists(
    st.tuples(st.one_of(st.none(), st.integers(0, 6000)), st.lists(row_st, max_size=6)),
    min_size=1,
    max_size=3,
)
ref_st = st.one_of(st.none(), st.sampled_from([date(2024, 3, 1), date(2024, 12, 31)]))


def _build(db, pages_spec):
    batch = ImportBatch(year=2024)
    db.add(batch)
    db.flush()
    for number, (written, rows) in enumerate(pages_spec, start=1):
        key = uuid4().hex
        page = Page(
            status="ready_for_review",
            page_number=number,
            import_batch_id=batch.id,
            image_key=f"{key}.png",
            image_format="png",
            image_sha256=key + "0" * 32,
            model_used="m1",
            written_total_paisa=written,
        )
        db.add(page)
        db.flush()
        for line, spec in enumerate(rows, start=1):
            customer_id = None
            if spec["linked"]:
                customer = db.scalar(select(Customer).where(Customer.name == spec["customer"]))
                customer_id = customer.id if customer else None
            db.add(_row(page.id, line, spec, customer_id))
    db.flush()
    return batch


def _row(page_id, line, spec, customer_id) -> PageRow:
    flags = {
        f"{f}_{s}": v
        for f in ("item", "date", "customer", "amount_paisa", "type")
        for s, v in (("confidence", "high"), ("unclear", False))
    }
    return PageRow(
        page_id=page_id, line_number=line, status=spec["status"],
        date_current=spec["day"], date_ai=spec["day"],
        customer_current=spec["customer"], customer_ai=spec["customer"],
        amount_paisa_current=spec["amount"], amount_paisa_ai=spec["amount"],
        type_current=spec["type"], type_ai=spec["type"],
        bbox_x_min=0.0, bbox_y_min=0.0, bbox_x_max=1.0, bbox_y_max=1.0,
        customer_id=customer_id, **flags,
    )


def _snapshot(db) -> dict[str, list]:
    """Every table except audit_reports, as sorted lists of row tuples."""
    db.flush()
    out = {}
    for table in Base.metadata.sorted_tables:
        if table.name == "audit_reports":
            continue
        rows = db.execute(select(table)).all()
        out[table.name] = sorted(map(repr, rows))
    return out


def _stable(report) -> tuple:
    return (report.page_id, report.reference_date, report.model_used,
            report.totals_status, report.payload)


@settings(max_examples=60, deadline=None,
          suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(spec=pages_st, ref=ref_st, repeats=st.integers(1, 3))
def test_generation_is_pure_and_deterministic(db, spec, ref, repeats):
    for name in NAMES[:2]:
        if db.scalar(select(Customer).where(Customer.name == name)) is None:
            db.add(Customer(name=name))
    db.flush()
    batch = _build(db, spec)
    before = _snapshot(db)

    first = generate_for_batch(db, batch, ref, lambda: T0)
    first_stable = sorted(_stable(r) for r in first)
    assert sorted(r.revision for r in first) == [1] * len(first)
    assert _snapshot(db) == before

    for n in range(2, repeats + 2):
        later = T0 + timedelta(minutes=n)
        again = generate_for_batch(db, batch, ref, lambda: later)
        assert [r.revision for r in again] == [n] * len(again)
        assert all(r.generated_at == later for r in again)
        assert sorted(_stable(r) for r in again) == first_stable
        assert _snapshot(db) == before

    assert db.scalar(select(Entry.id).limit(1)) is None
    # A duplicate line never changes the row's status.
    statuses = {r.status for p in db.scalars(select(Page).where(Page.import_batch_id == batch.id))
                for r in db.scalars(select(PageRow).where(PageRow.page_id == p.id))}
    assert statuses <= {"proposed", "rejected"}
