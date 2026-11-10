"""Property 23: confirm creates exactly the Entry the row describes, or changes nothing.

A successful ``POST /pages/{id}/rows/{id}/confirm`` creates one confirmed Entry
carrying the row's Current_Values, notes, Source and confidences, stores
``entry_id``, sets the row ``confirmed`` and writes three audit records (actor
``shopkeeper``). Any failure (ROW_INCOMPLETE, CUSTOMER_NOT_FOUND,
DUPLICATE_ENTRY, injected persistence failure) leaves the row ``proposed``, adds
no Entry and no Audit_Record, and leaves balances unchanged.

**Validates: Requirements 1.22, 3.17, 3.18, 3.19, 3.20, 3.21, 3.22, 9.15, 9.16**
"""
from __future__ import annotations

import uuid
from typing import Any

from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import select

from app.main import app
from app.models.audit import AuditRecord
from app.models.customer import Customer
from app.models.entry import Entry
from app.models.page import Page
from app.models.page_row import PageRow
from app.services import row_service
from tests.helpers import make_env

CONF = ["high", "medium", "low"]


@st.composite
def row_cases(draw) -> dict[str, Any]:
    return {
        "scenario": draw(
            st.sampled_from(
                ["success", "incomplete", "deleted_customer", "duplicate", "injected"]
            )
        ),
        "missing": draw(
            st.lists(
                st.sampled_from(["date", "customer", "amount_paisa", "type"]),
                min_size=1,
                max_size=4,
                unique=True,
            )
        ),
        "date": draw(st.sampled_from(["2024-11-05", "2024-01-31", "2024-02-29"])),
        "amount": draw(st.integers(min_value=1, max_value=999_999_999_999)),
        "type": draw(st.sampled_from(["udhaar", "jama"])),
        "item": draw(st.sampled_from(["Sugar", "چینی", "x" * 100])),
        "conf": draw(st.tuples(*[st.sampled_from(CONF)] * 3)),
        "line": draw(st.integers(min_value=1, max_value=30)),
        "other_entries": draw(
            st.lists(
                st.tuples(st.sampled_from(["udhaar", "jama"]), st.integers(1, 10**6)),
                max_size=3,
            )
        ),
    }


def _seed(env, case: dict[str, Any]) -> tuple[str, str, str]:
    s = env.session
    customer = Customer(name="Ali")
    s.add(customer)
    page = Page(
        id=str(uuid.uuid4()),
        status="ready_for_review",
        page_number=1,
        year=2024,
        image_key="k.png",
        image_format="png",
        image_sha256="0" * 64,
        model_used="primary-test-model",
        models_tried=["primary-test-model"],
        warnings=[],
    )
    s.add(page)
    s.flush()
    for entry_type, amount in case["other_entries"]:
        s.add(
            Entry(
                customer_id=customer.id,
                amount_paisa=amount,
                entry_type=entry_type,
                entry_date="2024-10-01",
                source="manual",
                status="confirmed",
            )
        )
    missing = set(case["missing"]) if case["scenario"] == "incomplete" else set()
    row = PageRow(
        page_id=page.id,
        line_number=case["line"],
        status="proposed",
        bbox_x_min=0.1,
        bbox_y_min=0.1,
        bbox_x_max=0.9,
        bbox_y_max=0.2,
        warnings=[],
        customer_id=None if "customer" in missing else customer.id,
        link_status="unresolved" if "customer" in missing else "shopkeeper",
        date_ai=case["date"],
        date_current=None if "date" in missing else case["date"],
        date_confidence=case["conf"][2],
        customer_ai="Ali",
        customer_current="Ali",
        customer_confidence="high",
        item_ai=case["item"],
        item_current=case["item"],
        item_confidence="high",
        amount_paisa_ai=case["amount"],
        amount_paisa_current=None if "amount_paisa" in missing else case["amount"],
        amount_paisa_confidence=case["conf"][0],
        type_ai=case["type"],
        type_current=None if "type" in missing else case["type"],
        type_confidence=case["conf"][1],
        date_unclear=False,
        customer_unclear=False,
        item_unclear=False,
        amount_paisa_unclear=False,
        type_unclear=False,
    )
    s.add(row)
    if case["scenario"] == "deleted_customer":
        customer.deleted = True
    if case["scenario"] == "duplicate":
        s.add(
            Entry(
                customer_id=customer.id,
                amount_paisa=case["amount"],
                entry_type=case["type"],
                entry_date=case["date"],
                source=f"page:{page.id}:row{case['line']}",
                status="confirmed",
            )
        )
    s.commit()
    return page.id, row.id, customer.id


def _counts(env) -> tuple[int, int]:
    env.session.expire_all()
    entries = len(env.session.scalars(select(Entry)).all())
    audits = len(env.session.scalars(select(AuditRecord)).all())
    return entries, audits


def _balance(env, customer_id: str) -> int:
    env.session.expire_all()
    rows = env.session.scalars(
        select(Entry).where(
            Entry.customer_id == customer_id,
            Entry.status == "confirmed",
            Entry.deleted.is_(False),
        )
    ).all()
    return sum(e.amount_paisa if e.entry_type == "udhaar" else -e.amount_paisa for e in rows)


@settings(
    max_examples=50,
    deadline=None,
    suppress_health_check=[
        HealthCheck.too_slow,
        HealthCheck.data_too_large,
        HealthCheck.function_scoped_fixture,
    ],
)
@given(case=row_cases())
def test_confirm_is_atomic(case, monkeypatch):
    with make_env() as env:
        page_id, row_id, customer_id = _seed(env, case)
        entries_before, audits_before = _counts(env)
        balance_before = _balance(env, customer_id)
        scenario = case["scenario"]

        with monkeypatch.context() as mp:
            if scenario == "injected":
                real = row_service.write_audit

                def failing(db, action, *args, **kwargs):
                    if action == "page_row.confirm":
                        raise RuntimeError("injected persistence failure")
                    return real(db, action, *args, **kwargs)

                mp.setattr(row_service, "write_audit", failing)
            client = TestClient(app, raise_server_exceptions=False)
            response = client.post(f"/pages/{page_id}/rows/{row_id}/confirm")
        if scenario == "injected":
            assert response.status_code == 500
            env.session.close()  # what get_db does when the request ends

        env.session.expire_all()
        row = env.session.get(PageRow, row_id)

        if scenario == "success":
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["status"] == "confirmed"
            assert row.status == "confirmed" and row.entry_id == body["entry_id"]
            entry = env.session.get(Entry, row.entry_id)
            assert entry.status == "confirmed" and entry.deleted is False
            assert entry.customer_id == customer_id
            assert entry.amount_paisa == case["amount"]
            assert entry.entry_type == case["type"]
            assert entry.entry_date == case["date"]
            assert entry.notes == case["item"]
            assert entry.source == f"page:{page_id}:row{case['line']}"
            assert (
                entry.confidence_amount,
                entry.confidence_type,
                entry.confidence_date,
            ) == tuple(case["conf"])

            entries_after, audits_after = _counts(env)
            assert entries_after == entries_before + 1
            assert audits_after == audits_before + 3
            audits = env.session.scalars(
                select(AuditRecord).where(
                    AuditRecord.record_id.in_([entry.id, row.id])
                )
            ).all()
            assert sorted(a.action_type for a in audits) == [
                "entry.confirm",
                "entry.create",
                "page_row.confirm",
            ]
            assert {a.actor for a in audits} == {"shopkeeper"}
            sign = 1 if case["type"] == "udhaar" else -1
            assert _balance(env, customer_id) == balance_before + sign * case["amount"]
            return

        expected = {
            "incomplete": (422, "ROW_INCOMPLETE"),
            "deleted_customer": (404, "CUSTOMER_NOT_FOUND"),
            "duplicate": (409, "DUPLICATE_ENTRY"),
        }
        if scenario != "injected":
            status, code = expected[scenario]
            assert response.status_code == status, response.text
            assert response.json()["error_code"] == code
        if scenario == "incomplete":
            assert set(response.json()["missing_fields"]) == set(case["missing"])

        assert row.status == "proposed" and row.entry_id is None
        assert _counts(env) == (entries_before, audits_before)
        assert _balance(env, customer_id) == balance_before
