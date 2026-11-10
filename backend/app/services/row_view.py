"""Read-only row and page views for page-review.

Kept apart from ``row_service`` and ``page_service`` so neither imports the
other. Nothing here writes to the database or commits.
"""

from typing import Literal, cast

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.entry import Entry
from app.models.page import Page
from app.models.page_row import PageRow
from app.schemas.page_review import (
    ArithmeticRead,
    BBoxRead,
    CustomerLinkRead,
    FieldState,
    PageRead,
    PageRowRead,
    PageWithRows,
    RowFields,
)
from app.services import row_rules
from app.services.name_matcher import CustomerDirectory, MatchResult, match

ROW_STATUSES = ("proposed", "confirmed", "rejected")


def crop_url(page_id: str, row_id: str) -> str:
    return f"/pages/{page_id}/rows/{row_id}/crop"


def _field(row: PageRow, name: str) -> FieldState:
    return FieldState(
        current=getattr(row, f"{name}_current"),
        ai=getattr(row, f"{name}_ai"),
        confidence=getattr(row, f"{name}_confidence"),
        unclear=bool(getattr(row, f"{name}_unclear")),
        edited=bool(getattr(row, f"{name}_edited")),
        raw_text=getattr(row, f"{name}_raw"),
    )


def duplicate_entry_ids(db: Session, row: PageRow) -> list[str]:
    """Confirmed, non-deleted Entries equal in customer, amount, type and date.

    Any `source` counts. Empty unless the row is complete. The row's own
    Entry is never listed.
    """
    if not row_rules.is_complete(row):
        return []
    stmt = (
        select(Entry.id)
        .where(
            Entry.status == "confirmed",
            Entry.deleted.is_(False),
            Entry.customer_id == row.customer_id,
            Entry.amount_paisa == row.amount_paisa_current,
            Entry.entry_type == row.type_current,
            Entry.entry_date == row.date_current,
        )
        .order_by(Entry.created_at, Entry.id)
    )
    if row.entry_id is not None:
        stmt = stmt.where(Entry.id != row.entry_id)
    return list(db.scalars(stmt))


def _customer_link(db: Session, row: PageRow) -> CustomerLinkRead:
    name = None
    if row.customer_id is not None:
        customer = db.get(Customer, row.customer_id)
        name = customer.name if customer is not None else None
    return CustomerLinkRead(
        customer_id=row.customer_id,
        customer_name=name,
        link_status=cast(Literal["unresolved", "auto_exact", "shopkeeper"], row.link_status),
    )


def _entry_status(db: Session, row: PageRow) -> str | None:
    if row.entry_id is None:
        return None
    entry = db.get(Entry, row.entry_id)
    return entry.status if entry is not None else None


def row_read_model(
    db: Session,
    page: Page,
    row: PageRow,
    directory: CustomerDirectory,
) -> PageRowRead:
    """Build the `PageRowRead`; the live match is only computed for `proposed` rows."""
    live_match: MatchResult | None = None
    if row.status == "proposed":
        live_match = match(row.customer_current, directory)
    missing = row_rules.missing_fields(row)
    return PageRowRead(
        row_id=row.id,
        page_id=page.id,
        line_number=row.line_number,
        status=row.status,
        fields=RowFields(
            date=_field(row, "date"),
            customer=_field(row, "customer"),
            item=_field(row, "item"),
            amount_paisa=_field(row, "amount_paisa"),
            type=_field(row, "type"),
        ),
        bbox=BBoxRead(
            x_min=row.bbox_x_min,
            y_min=row.bbox_y_min,
            x_max=row.bbox_x_max,
            y_max=row.bbox_y_max,
        ),
        crop_url=crop_url(page.id, row.id),
        warnings=list(row.warnings or []),
        missing_fields=missing,
        complete=not missing,
        eligible_for_confirm_all=row_rules.is_eligible(row),
        customer_link=_customer_link(db, row),
        match=live_match,
        entry_id=row.entry_id,
        entry_status=_entry_status(db, row),
        duplicate_of_entry_ids=duplicate_entry_ids(db, row),
    )


def row_counts(db: Session, page: Page) -> dict[str, int]:
    """Rows per status; all three keys are always present."""
    counts = {status: 0 for status in ROW_STATUSES}
    for status in db.scalars(select(PageRow.status).where(PageRow.page_id == page.id)):
        if status in counts:
            counts[status] += 1
    return counts


def _arithmetic(page: Page) -> ArithmeticRead | None:
    if page.written_total_paisa is None or page.computed_total_paisa is None:
        return None
    return ArithmeticRead(
        written_total_paisa=page.written_total_paisa,
        computed_total_paisa=page.computed_total_paisa,
        difference_paisa=page.difference_paisa or 0,
        mismatch=bool(page.arithmetic_mismatch),
        excluded_row_count=page.excluded_row_count or 0,
    )


def page_read_model(db: Session, page: Page) -> PageRead:
    """Page summary with row counts (no rows)."""
    return PageRead(
        page_id=page.id,
        status=cast(str, page.status),
        page_number=page.page_number,
        year=page.year,
        import_batch_id=page.import_batch_id,
        schema_name=page.schema_name,
        model_used=page.model_used,
        fallback_used=bool(page.fallback_used),
        models_tried=list(page.models_tried or []),
        arithmetic=_arithmetic(page),
        warnings=list(page.warnings or []),
        last_error_code=page.last_error_code,
        read_attempts=page.read_attempts or 0,
        row_counts=cast(dict, row_counts(db, page)),
        created_at=page.created_at,
    )


def page_with_rows(
    db: Session, page: Page, directory: CustomerDirectory | None = None
) -> PageWithRows:
    """Page summary plus every row in `line_number` order."""
    directory = directory if directory is not None else CustomerDirectory.load(db)
    rows = db.scalars(
        select(PageRow).where(PageRow.page_id == page.id).order_by(PageRow.line_number)
    )
    base = page_read_model(db, page)
    return PageWithRows(
        **base.model_dump(), rows=[row_read_model(db, page, r, directory) for r in rows]
    )
