"""Property test for the candidate listing.

# Feature: reminders-and-voice, Property 5: Candidate listing is exactly the owing, reachable customers, in order
# PBT-RV-5

**Validates: Requirements 2.2, 2.3, 2.4, 2.5, 11.9**
"""
from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient
from hypothesis import given

from app import dependencies as deps
from app.main import app
from tests.helpers import make_env, make_settings
from tests.helpers.ledger import build_ledger, independent_balance
from tests.strategies_reminders import ledger_specs

TODAY = date(2026, 6, 15)


@given(ledger_specs())
def test_candidates_are_exactly_the_owing_reachable_customers_in_order(
    tmp_path_factory, spec
) -> None:
    cfg = make_settings(tmp_path_factory.mktemp("rv05"))
    with make_env() as env:
        ids = build_ledger(env.session, spec)

        # Independent oracle: no ledger code involved.
        expected: dict[str, int] = {}
        has_phone: dict[str, bool] = {}
        for index, customer in enumerate(spec.customers):
            if customer.deleted or customer.do_not_remind:
                continue
            mine = [e for e in spec.entries if e.customer_index == index]
            balance = independent_balance(mine)
            if balance > 0:
                expected[ids[index]] = balance
                has_phone[ids[index]] = customer.phone is not None

        app.dependency_overrides[deps.get_settings] = lambda: cfg
        app.dependency_overrides[deps.get_today] = lambda: TODAY
        try:
            resp = TestClient(app).get("/reminders/candidates?limit=200")
        finally:
            app.dependency_overrides.pop(deps.get_settings, None)
            app.dependency_overrides.pop(deps.get_today, None)

        assert resp.status_code == 200
        body = resp.json()
        items = body["items"]

        assert body["total"] == len(expected)
        assert {i["customer_id"] for i in items} == set(expected)
        assert len(items) == len(expected)
        for item in items:
            cid = item["customer_id"]
            assert item["balance_paisa"] == expected[cid]
            assert item["has_phone"] is has_phone[cid]
            assert item["do_not_remind"] is False
            assert item["days_overdue"] >= 0

        keys = [(-i["days_overdue"], i["customer_name"], i["customer_id"]) for i in items]
        assert keys == sorted(keys)
