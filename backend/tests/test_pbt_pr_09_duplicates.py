"""PBT-PR-9 / Property 21: Duplicate_Lines are exact groups, order independent.

**Validates: Requirements 6.10, 6.15, 6.16**
"""

from __future__ import annotations

import random
from collections import defaultdict
from datetime import date

from hypothesis import given, settings
from hypothesis import strategies as st

from app.services.audit_report import (
    NOT_READ_PAGE_STATUSES,
    PageFacts,
    RowFacts,
    build_reports,
)

KEYS = ["c1", "c2", "name:ali", "name:sara"]
DATES = ["2024-11-01", "2024-11-02", "2024-12-15"]
AMOUNTS = [100, 250, 5000]
ROW_STATUSES = ["proposed", "confirmed", "rejected"]
PAGE_STATUSES = ["ready", "reviewed", "pending_read"]


@st.composite
def scenario(draw):
    n_pages = draw(st.integers(1, 4))
    numbers = draw(st.permutations(range(1, n_pages + 1)))
    pages = [
        PageFacts(
            f"p{i}", numbers[i], draw(st.sampled_from(PAGE_STATUSES)), None, None
        )
        for i in range(n_pages)
    ]
    rows: list[RowFacts] = []
    for page in pages:
        n_rows = draw(st.integers(0, 6))
        lines = draw(st.permutations(range(1, 7)))[:n_rows]
        for line in lines:
            rows.append(
                RowFacts(
                    row_id=f"{page.page_id}-r{line}",
                    page_id=page.page_id,
                    page_number=page.page_number,
                    line_number=line,
                    status=draw(st.sampled_from(ROW_STATUSES)),
                    ai_amount_paisa=None,
                    date=draw(st.sampled_from(DATES)),
                    amount_paisa=draw(st.sampled_from(AMOUNTS)),
                    type=draw(st.sampled_from(["udhaar", "jama"])),
                    customer_key=draw(st.sampled_from(KEYS)),
                )
            )
    return pages, rows


def _reference(pages, rows, page_id):
    """Independent reference: {(key, amount, type, date): [row_id,...]}."""
    read = {p.page_id for p in pages if p.status not in NOT_READ_PAGE_STATUSES}
    buckets = defaultdict(list)
    for r in rows:
        if r.page_id in read and r.status != "rejected":
            buckets[(r.customer_key, r.amount_paisa, r.type, r.date)].append(r)
    expected = {}
    for k, members in buckets.items():
        if len(members) >= 2 and any(m.page_id == page_id for m in members):
            members.sort(key=lambda m: (m.page_number, m.line_number))
            expected[k] = [m.row_id for m in members]
    return expected


def _flatten(report):
    return [
        (g.customer_key, g.amount_paisa, g.type, g.date,
         tuple(o.row_id for o in g.occurrences))
        for g in report.duplicate_lines
    ]


@settings(max_examples=100, deadline=None)
@given(scenario(), st.randoms(use_true_random=False))
def test_duplicate_groups_exact_and_order_independent(data, rnd: random.Random):
    pages, rows = data
    ref_date = date(2025, 1, 1)
    reports = build_reports(pages, rows, ref_date)

    for page in pages:
        report = reports[page.page_id]
        expected = _reference(pages, rows, page.page_id)
        if page.status in NOT_READ_PAGE_STATUSES:
            assert report.duplicate_lines == ()
            continue
        got = {}
        for g in report.duplicate_lines:
            assert len(g.occurrences) >= 2
            assert any(o.page_id == page.page_id for o in g.occurrences)
            ordered = [(o.page_number, o.line_number) for o in g.occurrences]
            assert ordered == sorted(ordered)
            got[(g.customer_key, g.amount_paisa, g.type, g.date)] = [
                o.row_id for o in g.occurrences
            ]
        # exact groups, none missing, no rejected rows
        assert got == expected
        rejected = {r.row_id for r in rows if r.status == "rejected"}
        assert not rejected & {rid for ids in got.values() for rid in ids}

    # permuting page and row supply order does not change the result
    shuffled_pages, shuffled_rows = list(pages), list(rows)
    rnd.shuffle(shuffled_pages)
    rnd.shuffle(shuffled_rows)
    again = build_reports(shuffled_pages, shuffled_rows, ref_date)
    assert {pid: _flatten(r) for pid, r in again.items()} == {
        pid: _flatten(r) for pid, r in reports.items()
    }


def test_example_cross_page_duplicate():
    pages = [PageFacts("a", 2, "ready", None, None), PageFacts("b", 1, "ready", None, None)]
    mk = lambda rid, pid, pn, ln, st_="proposed": RowFacts(  # noqa: E731
        rid, pid, pn, ln, st_, None, "2024-11-01", 500, "udhaar", "c1"
    )
    rows = [mk("ra", "a", 2, 1), mk("rb", "b", 1, 3), mk("rx", "b", 1, 4, "rejected")]
    group = build_reports(pages, rows, None)["a"].duplicate_lines[0]
    assert [o.row_id for o in group.occurrences] == ["rb", "ra"]
