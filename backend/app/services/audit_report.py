"""Audit_Report analysis (pure part).

Totals, Suspicious_Gaps and Duplicate_Lines for the Pages of one Import_Batch.
No database access, no clock, no randomness: the same input gives the same
output (Requirement 6, criterion 19). Money is integer paisa throughout.

Customer_Key values arrive precomputed in ``RowFacts.customer_key`` (linked
customer id, an exact live match id, or ``name:<Name_Key>``). The database
layer is added in a later task.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit_report import AuditReportRow
from app.models.customer import Customer
from app.models.import_batch import ImportBatch
from app.models.page import Page
from app.models.page_row import PageRow
from app.schemas.imports import AuditReportRead
from app.services.name_matcher import CustomerDirectory, match, name_key

GAP_THRESHOLD_DAYS = 60

STATUS_MATCH = "match"
STATUS_MISMATCH = "mismatch"
STATUS_NO_WRITTEN_TOTAL = "no_written_total"
STATUS_NOT_READ = "not_read"

NOT_READ_PAGE_STATUSES = frozenset({"queued", "reading", "pending_read"})
VALID_TYPES = frozenset({"udhaar", "jama"})
REJECTED_ROW_STATUS = "rejected"


@dataclass(frozen=True)
class PageFacts:
    page_id: str
    page_number: int | None
    status: str
    model_used: str | None
    written_total_paisa: int | None


@dataclass(frozen=True)
class RowFacts:
    row_id: str
    page_id: str
    page_number: int | None
    line_number: int
    status: str
    ai_amount_paisa: int | None
    date: str | None
    amount_paisa: int | None
    type: str | None
    customer_key: str | None
    display_name: str | None = None
    customer_id: str | None = None


@dataclass(frozen=True)
class Totals:
    written_total_paisa: int | None
    computed_total_paisa: int | None
    difference_paisa: int | None
    excluded_row_count: int | None
    status: str


@dataclass(frozen=True)
class Gap:
    customer_key: str
    display_name: str | None
    customer_id: str | None
    gap_days: int
    last_jama_date: str | None
    outstanding_paisa: int


@dataclass(frozen=True)
class Occurrence:
    page_id: str
    page_number: int | None
    line_number: int
    row_id: str


@dataclass(frozen=True)
class DuplicateGroup:
    customer_key: str
    amount_paisa: int
    type: str
    date: str
    occurrences: tuple[Occurrence, ...]


@dataclass(frozen=True)
class ReportData:
    page_id: str
    page_number: int | None
    model_used: str | None
    reference_date: date | None
    totals: Totals
    suspicious_gaps: tuple[Gap, ...] = field(default_factory=tuple)
    duplicate_lines: tuple[DuplicateGroup, ...] = field(default_factory=tuple)


def _parse_iso(value: str | None) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _is_positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _page_sort_key(page_number: int | None) -> tuple[int, int]:
    return (1, 0) if page_number is None else (0, page_number)


def _row_sort_key(row: RowFacts) -> tuple[tuple[int, int], int, str]:
    return (_page_sort_key(row.page_number), row.line_number, row.row_id)


def compute_totals(page: PageFacts, rows: Iterable[RowFacts]) -> Totals:
    """Totals of one Page from the AI values as read (all rows, rejected too)."""
    if page.status in NOT_READ_PAGE_STATUSES:
        return Totals(None, None, None, None, STATUS_NOT_READ)
    amounts = [r.ai_amount_paisa for r in rows if r.ai_amount_paisa is not None]
    excluded = sum(1 for r in rows if r.ai_amount_paisa is None)
    computed = sum(amounts)
    written = page.written_total_paisa
    if written is None:
        return Totals(None, computed, None, excluded, STATUS_NO_WRITTEN_TOTAL)
    difference = written - computed
    status = STATUS_MATCH if difference == 0 else STATUS_MISMATCH
    return Totals(written, computed, difference, excluded, status)


def is_auditable(row: RowFacts) -> bool:
    """Non-rejected, valid date, positive amount, valid type, has a key."""
    return (
        row.status != REJECTED_ROW_STATUS
        and _parse_iso(row.date) is not None
        and _is_positive_int(row.amount_paisa)
        and row.type in VALID_TYPES
        and bool(row.customer_key)
    )


def resolve_reference_date(
    requested: date | None, auditable: Sequence[RowFacts]
) -> date | None:
    """Given date, else the latest auditable date; None with no auditable row."""
    if not auditable:
        return None
    if requested is not None:
        return requested
    dates = [d for d in (_parse_iso(r.date) for r in auditable) if d is not None]
    return max(dates) if dates else None


def _group_by_key(rows: Iterable[RowFacts]) -> dict[str, list[RowFacts]]:
    groups: dict[str, list[RowFacts]] = {}
    for row in rows:
        groups.setdefault(row.customer_key or "", []).append(row)
    return groups


def _gap_for_key(
    key: str, rows_k: list[RowFacts], reference: date
) -> Gap | None:
    dated = [r for r in rows_k if (_parse_iso(r.date) or reference) <= reference]
    dated = [r for r in dated if _parse_iso(r.date) is not None]
    if not dated:
        return None
    net = sum(
        r.amount_paisa if r.type == "udhaar" else -r.amount_paisa  # type: ignore[operator]
        for r in dated
    )
    jama_dates = [r.date for r in dated if r.type == "jama"]
    if jama_dates:
        anchor_text = max(jama_dates)  # type: ignore[type-var]
    else:
        anchor_text = min(r.date for r in dated if r.type == "udhaar")  # type: ignore[type-var]
    anchor = _parse_iso(anchor_text)
    if anchor is None:
        return None
    gap_days = (reference - anchor).days
    if net <= 0 or gap_days < GAP_THRESHOLD_DAYS:
        return None
    ordered = sorted(rows_k, key=_row_sort_key)
    display = next((r.display_name for r in ordered if r.display_name), None)
    customer_id = None if key.startswith("name:") else key
    return Gap(
        customer_key=key,
        display_name=display,
        customer_id=customer_id,
        gap_days=gap_days,
        last_jama_date=max(jama_dates) if jama_dates else None,  # type: ignore[type-var]
        outstanding_paisa=net,
    )


def suspicious_gaps_for_page(
    page_id: str, auditable: Sequence[RowFacts], reference: date | None
) -> tuple[Gap, ...]:
    if reference is None:
        return ()
    gaps: list[Gap] = []
    for key, rows_k in _group_by_key(auditable).items():
        if not any(r.page_id == page_id for r in rows_k):
            continue
        gap = _gap_for_key(key, rows_k, reference)
        if gap is not None:
            gaps.append(gap)
    gaps.sort(key=lambda g: (-g.gap_days, g.customer_key))
    return tuple(gaps)


def duplicate_groups_for_page(
    page_id: str, auditable: Sequence[RowFacts]
) -> tuple[DuplicateGroup, ...]:
    groups: dict[tuple[str, int, str, str], list[RowFacts]] = {}
    for row in auditable:
        key = (row.customer_key or "", row.amount_paisa, row.type, row.date)  # type: ignore[arg-type]
        groups.setdefault(key, []).append(row)
    result: list[DuplicateGroup] = []
    for (ckey, amount, typ, day), members in groups.items():
        if len(members) < 2 or not any(m.page_id == page_id for m in members):
            continue
        occurrences = tuple(
            Occurrence(m.page_id, m.page_number, m.line_number, m.row_id)
            for m in sorted(members, key=_row_sort_key)
        )
        result.append(DuplicateGroup(ckey, amount, typ, day, occurrences))
    result.sort(key=lambda g: (g.date, g.customer_key, g.amount_paisa, g.type))
    return tuple(result)


def build_reports(
    pages: Sequence[PageFacts],
    rows: Sequence[RowFacts],
    reference_date: date | None,
) -> dict[str, ReportData]:
    """Build one ReportData per Page, keyed by page_id. Pure and deterministic."""
    read_ids = {p.page_id for p in pages if p.status not in NOT_READ_PAGE_STATUSES}
    rows_by_page: dict[str, list[RowFacts]] = {}
    for row in rows:
        rows_by_page.setdefault(row.page_id, []).append(row)

    auditable = sorted(
        (r for r in rows if r.page_id in read_ids and is_auditable(r)),
        key=_row_sort_key,
    )
    reference = resolve_reference_date(reference_date, auditable)

    reports: dict[str, ReportData] = {}
    for page in sorted(pages, key=lambda p: (_page_sort_key(p.page_number), p.page_id)):
        totals = compute_totals(page, rows_by_page.get(page.page_id, []))
        if totals.status == STATUS_NOT_READ:
            reports[page.page_id] = ReportData(
                page.page_id, page.page_number, None, reference, totals
            )
            continue
        reports[page.page_id] = ReportData(
            page_id=page.page_id,
            page_number=page.page_number,
            model_used=page.model_used,
            reference_date=reference,
            totals=totals,
            suspicious_gaps=suspicious_gaps_for_page(page.page_id, auditable, reference),
            duplicate_lines=duplicate_groups_for_page(page.page_id, auditable),
        )
    return reports


# --------------------------------------------------------------------------
# Database layer
# --------------------------------------------------------------------------
def _facts_for_page(page: "Page") -> PageFacts:
    return PageFacts(
        page_id=page.id,
        page_number=page.page_number,
        status=page.status,
        model_used=page.model_used,
        written_total_paisa=page.written_total_paisa,
    )


def _customer_key_for(
    row: "PageRow", directory: CustomerDirectory
) -> tuple[str | None, str | None]:
    """Return ``(customer_key, linked_or_exact_customer_id)`` for one row."""
    if row.customer_id:
        return row.customer_id, row.customer_id
    text = row.customer_current
    if row.customer_unclear or text is None or not text.strip():
        return None, None
    result = match(text, directory)
    if result.status == "exact" and len(result.candidates) == 1:
        cid = result.candidates[0].customer_id
        return cid, cid
    key = name_key(text)
    return (f"name:{key}" if key else None), None


def _row_facts(
    page: "Page", row: "PageRow", directory: CustomerDirectory, names: dict[str, str]
) -> RowFacts:
    key, resolved_id = _customer_key_for(row, directory)
    display = names.get(resolved_id) if resolved_id else None
    if display is None and row.customer_current and row.customer_current.strip():
        display = row.customer_current.strip()
    return RowFacts(
        row_id=row.id,
        page_id=page.id,
        page_number=page.page_number,
        line_number=row.line_number,
        status=row.status,
        ai_amount_paisa=row.amount_paisa_ai,
        date=row.date_current,
        amount_paisa=row.amount_paisa_current,
        type=row.type_current,
        customer_key=key,
        display_name=display,
        customer_id=resolved_id,
    )


def report_payload(report: ReportData) -> dict:
    """JSON-safe payload (integer paisa, ISO text dates)."""
    t = report.totals
    return {
        "totals": {
            "written_total_paisa": t.written_total_paisa,
            "computed_total_paisa": t.computed_total_paisa,
            "difference_paisa": t.difference_paisa,
            "excluded_row_count": t.excluded_row_count,
            "status": t.status,
        },
        "suspicious_gaps": [
            {
                "customer_key": g.customer_key,
                "display_name": g.display_name or "",
                "customer_id": g.customer_id,
                "gap_days": g.gap_days,
                "last_jama_date": g.last_jama_date,
                "outstanding_paisa": g.outstanding_paisa,
            }
            for g in report.suspicious_gaps
        ],
        "duplicate_lines": [
            {
                "customer_key": d.customer_key,
                "amount_paisa": d.amount_paisa,
                "type": d.type,
                "date": d.date,
                "occurrences": [
                    {
                        "page_id": o.page_id,
                        "page_number": o.page_number,
                        "line_number": o.line_number,
                        "row_id": o.row_id,
                    }
                    for o in d.occurrences
                ],
            }
            for d in report.duplicate_lines
        ],
    }


def generate_for_batch(
    db: Session,
    batch: "ImportBatch",
    reference_date: date | None,
    clock: Callable[[], datetime],
) -> list[AuditReportRow]:
    """Build and upsert one audit report per Page of ``batch``.

    Reads Pages, rows and customers; writes only ``audit_reports``. Flushes but
    does not commit: the caller owns the transaction.
    """
    pages = list(
        db.scalars(select(Page).where(Page.import_batch_id == batch.id)).all()
    )
    if not pages:
        return []
    page_by_id = {p.id: p for p in pages}
    rows = db.scalars(
        select(PageRow)
        .where(PageRow.page_id.in_(list(page_by_id)))
        .order_by(PageRow.page_id, PageRow.line_number)
    ).all()
    directory = CustomerDirectory.load(db)
    names = {e.customer_id: e.customer_name for e in directory}
    # Linked customers may be soft-deleted; still show their name.
    missing = {r.customer_id for r in rows if r.customer_id} - set(names)
    if missing:
        for cid, name in db.execute(
            select(Customer.id, Customer.name).where(Customer.id.in_(missing))
        ):
            names[cid] = name

    page_facts = [_facts_for_page(p) for p in pages]
    row_facts = [_row_facts(page_by_id[r.page_id], r, directory, names) for r in rows]
    reports = build_reports(page_facts, row_facts, reference_date)

    existing = {
        r.page_id: r
        for r in db.scalars(
            select(AuditReportRow).where(AuditReportRow.page_id.in_(list(page_by_id)))
        ).all()
    }
    now = clock()
    stored: list[AuditReportRow] = []
    for page in sorted(pages, key=lambda p: (_page_sort_key(p.page_number), p.id)):
        report = reports[page.id]
        reference_text = (
            report.reference_date.isoformat() if report.reference_date else None
        )
        record = existing.get(page.id)
        if record is None:
            record = AuditReportRow(page_id=page.id, import_batch_id=batch.id, revision=1)
            db.add(record)
        else:
            record.revision = (record.revision or 0) + 1
        record.import_batch_id = batch.id
        record.generated_at = now
        record.reference_date = reference_text
        record.model_used = report.model_used
        record.totals_status = report.totals.status
        record.payload = report_payload(report)  # reassign, never mutate
        stored.append(record)
    db.flush()
    return stored


def report_read_model(record: AuditReportRow, page_number: int | None) -> AuditReportRead:
    """Stored report row -> API model (money stays integer paisa)."""
    payload = record.payload or {}
    return AuditReportRead(
        page_id=record.page_id,
        page_number=page_number,
        import_id=record.import_batch_id,
        revision=record.revision,
        generated_at=record.generated_at,
        reference_date=record.reference_date,
        model_used=record.model_used,
        totals=payload["totals"],
        suspicious_gaps=payload.get("suspicious_gaps", []),
        duplicate_lines=payload.get("duplicate_lines", []),
    )
