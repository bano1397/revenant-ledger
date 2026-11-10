"""Property 24 (PBT-PR-10): confirm-all confirms exactly the Eligible_Rows.

An independent Eligible_Row predicate (proposed, complete, date/amount/type
confidence high, no unclear field, resolved customer link) is compared with
``POST /pages/{id}/confirm-all``. Eligible rows without a conflict are
confirmed; every other ``proposed`` row is skipped with the right reason; a
conflicting eligible row is skipped with ``DUPLICATE_ENTRY`` and the loop goes
on; counts match; rejected, confirmed rows and other pages are untouched.

**Validates: Requirements 3.27, 3.28, 3.29, 3.30, 3.32**
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import select

from app.main import app
from app.models.customer import Customer
from app.models.entry import Entry
from app.models.page import Page
from app.models.page_row import PageRow
from tests.helpers import make_env

FIELDS = ("date", "customer", "item", "amount_paisa", "type")
N_CUSTOMERS = 3
CONFIDENCES = ["high", "high", "high", "medium", "low"]


@dataclass(frozen=True)
class Spec:
    status: str
    date: str | None
    amount: int | None
    type_: str | None
    conf: tuple[str, str, str]  # date, amount_paisa, type
    unclear: tuple[bool, bool, bool, bool, bool]  # FIELDS order
    customer: int | None  # index into customers
    conflict: bool


@st.composite
def specs(draw) -> Spec:
    return Spec(
        status=draw(st.sampled_from(["proposed"] * 6 + ["rejected", "confirmed"])),
        date=draw(st.sampled_from([None, "2024-10-01", "2024-10-02", "2024-10-03"])),
        amount=draw(st.sampled_from([None, 0, 500, 1250, 99_900])),
        type_=draw(st.sampled_from([None, "udhaar", "jama"])),
        conf=(
            draw(st.sampled_from(CONFIDENCES)),
            draw(st.sampled_from(CONFIDENCES)),
            draw(st.sampled_from(CONFIDENCES)),
        ),
        unclear=tuple(draw(st.sampled_from([False, False, False, True])) for _ in FIELDS),
        customer=draw(st.sampled_from([None] + list(range(N_CUSTOMERS)))),
        conflict=draw(st.booleans()),
    )


def _oracle(s: Spec) -> str | None:
    """Independent expectation for a proposed row: None means 'eligible'."""
    if s.date is None or s.amount is None or s.amount <= 0 or s.type_ is None:
        return "ROW_INCOMPLETE"
    if s.customer is None:
        return "CUSTOMER_UNRESOLVED"
    if any(s.unclear):
        return "UNCLEAR_FIELD"
    if any(c != "high" for c in s.conf):
        return "LOW_CONFIDENCE"
    return None


def _make_row(page_id: str, line: int, s: Spec, customer_ids: list[str]) -> PageRow:
    values: dict[str, Any] = {}
    unclear = dict(zip(FIELDS, s.unclear))
    for name in FIELDS:
        values[f"{name}_unclear"] = unclear[name]
        values[f"{name}_confidence"] = "high"
    values["date_confidence"], values["amount_paisa_confidence"], values["type_confidence"] = s.conf
    values["customer_confidence"] = "high"
    values["item_confidence"] = "high"
    return PageRow(
        page_id=page_id,
        line_number=line,
        status=s.status,
        bbox_x_min=0.1,
        bbox_y_min=0.1,
        bbox_x_max=0.9,
        bbox_y_max=0.2,
        warnings=[],
        date_current=s.date,
        customer_current="Ali",
        item_current="Sugar",
        amount_paisa_current=s.amount,
        type_current=s.type_,
        customer_id=None if s.customer is None else customer_ids[s.customer],
        link_status="unresolved" if s.customer is None else "shopkeeper",
        **values,
    )


def _page(page_number: int, mismatch: bool | None) -> Page:
    return Page(
        id=str(uuid.uuid4()),
        status="ready_for_review",
        page_number=page_number,
        year=2024,
        image_key=f"k{page_number}",
        image_format="png",
        image_sha256="0" * 64,
        model_used="m",
        models_tried=["m"],
        warnings=[],
        arithmetic_mismatch=mismatch,
    )


def _row_state(env, row_id: str) -> dict[str, Any]:
    env.session.expire_all()
    row = env.session.get(PageRow, row_id)
    return {c.name: getattr(row, c.name) for c in PageRow.__table__.columns}


_SETTINGS = settings(
    max_examples=40,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)


@_SETTINGS
@given(
    rows=st.lists(specs(), min_size=0, max_size=9),
    mismatch=st.sampled_from([None, False, True]),
    acknowledge=st.sampled_from([None, False, True]),
)
def test_confirm_all_confirms_exactly_eligible_rows(rows, mismatch, acknowledge):
    with make_env() as env:
        session = env.session
        customers = [Customer(name=f"Cust{i}") for i in range(N_CUSTOMERS)]
        session.add_all(customers)
        page = _page(1, mismatch)
        other = _page(2, False)
        session.add_all([page, other])
        session.flush()
        customer_ids = [c.id for c in customers]

        db_rows: list[tuple[Spec, PageRow]] = []
        for line, s in enumerate(rows, start=1):
            row = _make_row(page.id, line, s, customer_ids)
            session.add(row)
            db_rows.append((s, row))
            # pre-existing confirmed photo entry with the same unique key
            if s.conflict and s.customer is not None and s.date and s.amount and s.type_:
                session.add(
                    Entry(
                        customer_id=customer_ids[s.customer],
                        amount_paisa=s.amount,
                        entry_type=s.type_,
                        entry_date=s.date,
                        source=f"page:{page.id}:row{line}",
                        status="confirmed",
                    )
                )
        other_spec = Spec("proposed", "2024-10-01", 700, "udhaar", ("high",) * 3,
                          (False,) * 5, 0, False)
        other_row = _make_row(other.id, 1, other_spec, customer_ids)
        session.add(other_row)
        session.commit()
        ids = [(s, r.id) for s, r in db_rows]
        other_id = other_row.id
        before = {rid: _row_state(env, rid) for _, rid in ids}
        other_before = _row_state(env, other_id)
        entries_before = session.scalar(select(Entry.id).limit(1))  # noqa: F841
        entry_count_before = len(session.scalars(select(Entry.id)).all())

        body = None if acknowledge is None else {"acknowledge_total_mismatch": acknowledge}
        response = TestClient(app).post(f"/pages/{page.id}/confirm-all", json=body)

        blocked = mismatch is True and acknowledge is not True
        if blocked:
            assert response.status_code == 409, response.text
            assert response.json()["error_code"] == "TOTAL_MISMATCH_UNACKNOWLEDGED"
            for _, rid in ids:
                assert _row_state(env, rid) == before[rid]
            assert _row_state(env, other_id) == other_before
            assert len(session.scalars(select(Entry.id)).all()) == entry_count_before
            return

        assert response.status_code == 200, response.text
        data = response.json()

        expected_confirmed: list[str] = []
        expected_skipped: dict[str, str] = {}
        for s, rid in ids:
            if s.status != "proposed":
                continue
            reason = _oracle(s)
            if reason is None and s.conflict:
                reason = "DUPLICATE_ENTRY"
            if reason is None:
                expected_confirmed.append(rid)
            else:
                expected_skipped[rid] = reason

        skipped = {item["row_id"]: item["reason"] for item in data["skipped"]}
        assert sorted(data["confirmed"]) == sorted(expected_confirmed)
        assert len(set(data["confirmed"])) == len(data["confirmed"])
        assert skipped == expected_skipped
        assert len(skipped) == len(data["skipped"])
        # every proposed row listed exactly once
        proposed_ids = sorted(rid for s, rid in ids if s.status == "proposed")
        assert sorted(data["confirmed"] + list(skipped)) == proposed_ids
        assert data["confirmed_count"] == len(expected_confirmed)
        assert data["skipped_count"] == len(expected_skipped)

        for s, rid in ids:
            after = _row_state(env, rid)
            if rid in expected_confirmed:
                assert after["status"] == "confirmed"
                assert after["entry_id"] is not None
                entry = session.get(Entry, after["entry_id"])
                assert entry.status == "confirmed"
                assert entry.amount_paisa == s.amount
                assert entry.entry_type == s.type_
                assert entry.entry_date == s.date
            else:
                assert after == before[rid]  # skipped, rejected, confirmed: untouched

        new_entries = len(session.scalars(select(Entry.id)).all()) - entry_count_before
        assert new_entries == len(expected_confirmed)
        assert _row_state(env, other_id) == other_before


def test_confirm_all_empty_page_returns_200():
    with make_env() as env:
        page = _page(1, None)
        env.session.add(page)
        env.session.commit()
        response = TestClient(app).post(f"/pages/{page.id}/confirm-all")
        assert response.status_code == 200, response.text
        assert response.json() == {
            "confirmed": [],
            "skipped": [],
            "confirmed_count": 0,
            "skipped_count": 0,
        }
