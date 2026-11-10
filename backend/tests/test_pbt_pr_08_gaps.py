"""PBT-PR-8 / Property 20: Suspicious_Gaps against an independent reference.

**Validates: Requirements 6.10, 6.11, 6.12, 6.13, 6.14**
"""

from __future__ import annotations

from datetime import date, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from app.services.audit_report import PageFacts, RowFacts, build_reports

BASE = date(2024, 1, 1)
KEYS = ["c1", "c2", "c3", "name:ali"]
READ_STATUSES = ["ready_for_review", "reviewed"]


# ---------------------------------------------------------------- strategies


@st.composite
def scenarios(draw):
    n_pages = draw(st.integers(1, 3))
    pages = [
        PageFacts(
            page_id=f"p{i}",
            page_number=i + 1,
            status=draw(st.sampled_from(READ_STATUSES + ["queued"])),
            model_used="m",
            written_total_paisa=None,
        )
        for i in range(n_pages)
    ]
    rows = []
    for idx in range(draw(st.integers(0, 14))):
        page = draw(st.sampled_from(pages))
        day = draw(st.integers(0, 200))
        valid = draw(st.integers(0, 9)) > 0  # ~10% non-auditable
        rows.append(
            RowFacts(
                row_id=f"r{idx}",
                page_id=page.page_id,
                page_number=page.page_number,
                line_number=idx + 1,
                status=draw(st.sampled_from(["proposed", "confirmed", "rejected"])),
                ai_amount_paisa=None,
                date=(BASE + timedelta(days=day)).isoformat()
                if valid
                else draw(st.sampled_from([None, "not-a-date"])),
                amount_paisa=draw(st.integers(1, 5000)),
                type=draw(st.sampled_from(["udhaar", "jama"])),
                customer_key=draw(st.sampled_from(KEYS)),
                display_name=f"D-{idx}",
            )
        )
    ref = draw(
        st.one_of(
            st.none(),
            st.integers(-20, 320).map(lambda d: BASE + timedelta(days=d)),
        )
    )
    return pages, rows, ref


# ----------------------------------------------------------------- reference


def reference_gaps(pages, rows, ref_in):
    """Plain loops: customers, sort by date, running balance."""
    read = {p.page_id for p in pages if p.status in READ_STATUSES}
    good = []
    for r in rows:
        if r.page_id not in read or r.status == "rejected":
            continue
        try:
            d = date.fromisoformat(r.date)
        except (TypeError, ValueError):
            continue
        good.append((d, r))
    if not good:
        return None, {p.page_id: {} for p in pages}
    ref = ref_in if ref_in is not None else max(d for d, _ in good)

    out = {p.page_id: {} for p in pages}
    for key in sorted({r.customer_key for _, r in good}):
        mine = sorted((d, r.type, r.amount_paisa) for d, r in good if r.customer_key == key)
        balance = 0
        last_jama = None
        first_udhaar = None
        for d, typ, amt in mine:
            if d > ref:
                break
            if typ == "udhaar":
                balance += amt
                if first_udhaar is None:
                    first_udhaar = d
            else:
                balance -= amt
                last_jama = d
        anchor = last_jama if last_jama is not None else first_udhaar
        if anchor is None or balance <= 0:
            continue
        days = (ref - anchor).days
        if days < 60:
            continue
        for p in {r.page_id for _, r in good if r.customer_key == key}:
            out[p][key] = (
                days,
                last_jama.isoformat() if last_jama else None,
                balance,
            )
    return ref, out


# ---------------------------------------------------------------- properties


@settings(max_examples=300, deadline=None)
@given(scenarios())
def test_gaps_match_reference(scn):
    pages, rows, ref_in = scn
    reports = build_reports(pages, rows, ref_in)
    ref, expected = reference_gaps(pages, rows, ref_in)
    for p in pages:
        report = reports[p.page_id]
        if p.status not in READ_STATUSES:
            assert report.suspicious_gaps == ()
            continue
        assert report.reference_date == ref
        got = {
            g.customer_key: (g.gap_days, g.last_jama_date, g.outstanding_paisa)
            for g in report.suspicious_gaps
        }
        assert len(got) == len(report.suspicious_gaps)
        assert got == expected[p.page_id]


@settings(max_examples=100, deadline=None)
@given(
    st.lists(
        st.sampled_from(["rejected", "bad"]),
        max_size=5,
    ),
    st.one_of(st.none(), st.just(BASE)),
)
def test_no_auditable_row_gives_null_reference_and_empty_list(kinds, ref_in):
    pages = [PageFacts("p0", 1, "ready_for_review", "m", None)]
    rows = [
        RowFacts(
            row_id=f"r{i}",
            page_id="p0",
            page_number=1,
            line_number=i + 1,
            status="rejected" if k == "rejected" else "proposed",
            ai_amount_paisa=None,
            date="2024-01-01" if k == "rejected" else None,
            amount_paisa=100,
            type="udhaar",
            customer_key="c1",
        )
        for i, k in enumerate(kinds)
    ]
    report = build_reports(pages, rows, ref_in)["p0"]
    assert report.reference_date is None
    assert report.suspicious_gaps == ()


# ------------------------------------------------------------------ examples


def _case(days: int, with_jama: bool = False):
    pages = [PageFacts("p0", 1, "ready_for_review", "m", None)]
    start = date(2024, 3, 1)
    rows = [
        RowFacts("r0", "p0", 1, 1, "proposed", None, start.isoformat(), 500, "udhaar", "c1"),
    ]
    if with_jama:
        rows.append(
            RowFacts("r1", "p0", 1, 2, "proposed", None, start.isoformat(), 100, "jama", "c1")
        )
    return pages, rows, start + timedelta(days=days)


def test_boundary_59_days_is_not_a_gap():
    pages, rows, ref = _case(59)
    assert build_reports(pages, rows, ref)["p0"].suspicious_gaps == ()


def test_boundary_60_days_is_a_gap():
    pages, rows, ref = _case(60)
    (gap,) = build_reports(pages, rows, ref)["p0"].suspicious_gaps
    assert (gap.gap_days, gap.outstanding_paisa, gap.last_jama_date) == (60, 500, None)


def test_jama_anchor_and_balance():
    pages, rows, ref = _case(60, with_jama=True)
    (gap,) = build_reports(pages, rows, ref)["p0"].suspicious_gaps
    assert gap.last_jama_date == "2024-03-01"
    assert gap.outstanding_paisa == 400
