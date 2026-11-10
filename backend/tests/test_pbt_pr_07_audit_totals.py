"""PBT-PR-7 / Property 19: audit totals use integer paisa and the AI values as read.

**Validates: Requirements 6.7, 6.8, 6.9**
"""

from __future__ import annotations

from dataclasses import replace

from hypothesis import given, settings, strategies as st

from app.services.audit_report import (
    NOT_READ_PAGE_STATUSES,
    PageFacts,
    RowFacts,
    build_reports,
    compute_totals,
)

READ_STATUSES = ["read", "reviewed", "partially_read", "failed"]
ai_amounts = st.one_of(st.none(), st.integers(min_value=-10**12, max_value=10**12))
written = st.one_of(st.none(), st.integers(min_value=0, max_value=10**13))


def _row(i: int, ai: int | None, **kw) -> RowFacts:
    base = dict(
        row_id=f"r{i}", page_id="p1", page_number=1, line_number=i, status="pending",
        ai_amount_paisa=ai, date="2024-01-01", amount_paisa=100, type="udhaar",
        customer_key="name:ali", display_name="Ali",
    )
    base.update(kw)
    return RowFacts(**base)


def _page(status: str, w: int | None) -> PageFacts:
    return PageFacts("p1", 1, status, "model", w)


@st.composite
def rows_strategy(draw):
    amounts = draw(st.lists(ai_amounts, max_size=20))
    return [_row(i, a) for i, a in enumerate(amounts, start=1)]


def _all_int(*vals) -> bool:
    return all(isinstance(v, int) and not isinstance(v, bool) for v in vals)


@settings(max_examples=100, deadline=None)
@given(rows=rows_strategy(), w=written, status=st.sampled_from(READ_STATUSES))
def test_totals_formulas_and_status(rows, w, status):
    t = compute_totals(_page(status, w), rows)
    non_null = [r.ai_amount_paisa for r in rows if r.ai_amount_paisa is not None]
    assert t.computed_total_paisa == sum(non_null)
    assert t.excluded_row_count == sum(1 for r in rows if r.ai_amount_paisa is None)
    assert _all_int(t.computed_total_paisa, t.excluded_row_count)
    if w is None:
        assert t.status == "no_written_total"
        assert t.written_total_paisa is None and t.difference_paisa is None
    else:
        assert t.written_total_paisa == w
        assert t.difference_paisa == w - t.computed_total_paisa
        assert _all_int(t.written_total_paisa, t.difference_paisa)
        assert t.status == ("match" if t.difference_paisa == 0 else "mismatch")


@settings(max_examples=50, deadline=None)
@given(
    rows=rows_strategy(),
    w=written,
    status=st.sampled_from(sorted(NOT_READ_PAGE_STATUSES)),
)
def test_not_read_pages_have_all_null_values(rows, w, status):
    t = compute_totals(_page(status, w), rows)
    assert t.status == "not_read"
    assert (t.written_total_paisa, t.computed_total_paisa, t.difference_paisa,
            t.excluded_row_count) == (None, None, None, None)
    report = build_reports([_page(status, w)], rows, None)["p1"]
    assert report.totals == t


@settings(max_examples=100, deadline=None)
@given(
    rows=rows_strategy(),
    w=written,
    status=st.sampled_from(READ_STATUSES),
    edits=st.lists(
        st.tuples(
            st.one_of(st.none(), st.integers(min_value=-10**9, max_value=10**9)),
            st.sampled_from(["udhaar", "jama", None]),
            st.one_of(st.none(), st.just("2023-05-05"), st.just("bad")),
            st.sampled_from(["pending", "confirmed", "rejected"]),
        ),
        max_size=20,
    ),
)
def test_current_value_edits_do_not_change_totals(rows, w, status, edits):
    edited = [
        replace(r, amount_paisa=amt, type=typ, date=dt, status=st_)
        for r, (amt, typ, dt, st_) in zip(rows, edits + [(None, None, None, "pending")] * len(rows))
    ]
    page = _page(status, w)
    assert compute_totals(page, edited) == compute_totals(page, rows)
    assert build_reports([page], edited, None)["p1"].totals == compute_totals(page, rows)


def test_recomputed_numbers_equal_stored_arithmetic_flag():
    # Shape of the stored ghost_reader flag (page columns): computed, written,
    # difference, excluded count and mismatch boolean.
    stored = {
        "computed_total_paisa": 150_000,
        "difference_paisa": 5_000,
        "excluded_row_count": 1,
        "arithmetic_mismatch": True,
    }
    rows = [_row(1, 100_000), _row(2, 50_000), _row(3, None)]
    t = compute_totals(_page("read", 155_000), rows)
    assert t.computed_total_paisa == stored["computed_total_paisa"]
    assert t.difference_paisa == stored["difference_paisa"]
    assert t.excluded_row_count == stored["excluded_row_count"]
    assert (t.status == "mismatch") == stored["arithmetic_mismatch"]
