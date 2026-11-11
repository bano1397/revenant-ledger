"""Property test: the Match_Status decides whether figures are returned.

# Feature: reminders-and-voice, Property 13: Match status decides whether figures are returned
# PBT-QV-5

**Validates: Requirements 9.6, 9.7, 9.8, 9.9, 11.16**
"""
from __future__ import annotations

from fastapi.testclient import TestClient
from hypothesis import given, strategies as st
from sqlalchemy import func, select

from app import dependencies as deps
from app.main import app
from app.models.customer import Customer
from tests.helpers import make_env, make_settings
from tests.helpers.ledger import build_ledger
from tests.strategies_reminders import customer_names, ledger_specs

FIGURE_KEYS = (
    "customer_id", "customer_name", "balance_paisa", "is_advance",
    "days_overdue", "oldest_unpaid_date",
)


@st.composite
def _scenario(draw):
    spec = draw(ledger_specs())
    known = [c.name for c in spec.customers]
    for c in spec.customers:
        known.extend(c.aliases)
    written = st.one_of(
        customer_names(),
        st.sampled_from(known) if known else customer_names(),
    )
    return spec, draw(written)


@given(_scenario())
def test_match_status_decides_whether_figures_are_returned(tmp_path_factory, scenario) -> None:
    spec, written = scenario
    cfg = make_settings(tmp_path_factory.mktemp("qv05"))
    with make_env() as env:
        build_ledger(env.session, spec)
        customers_before = env.session.scalar(select(func.count()).select_from(Customer))

        app.dependency_overrides[deps.get_settings] = lambda: cfg
        app.dependency_overrides[deps.get_extractor_provider] = lambda: (lambda: None)
        try:
            client = TestClient(app)
            resp = client.post("/queries", json={"text": f"{written} ka kitna udhaar hai"})
            assert resp.status_code == 200
            body = resp.json()

            status = body["match_status"]
            if body["intent"]["kind"] != "customer_balance":
                # The name part was empty after normalisation: nothing to match.
                assert status is None
                assert all(body[k] is None for k in FIGURE_KEYS)
            else:
                assert status in {"exact", "probable", "ambiguous", "none"}
                assert 0 <= len(body["candidates"]) <= 5
                scores = [c["score"] for c in body["candidates"] if "score" in c]
                assert scores == sorted(scores, reverse=True)

                if status == "exact":
                    cid = body["customer_id"]
                    assert cid is not None
                    bal = client.get(f"/balances/{cid}")
                    assert bal.status_code == 200
                    expected = bal.json()
                    assert body["customer_name"] == expected["customer_name"]
                    assert body["balance_paisa"] == expected["balance_paisa"]
                    assert body["is_advance"] == expected["is_advance"]
                    assert body["days_overdue"] == expected["days_overdue"]
                    assert body["oldest_unpaid_date"] == expected["oldest_unpaid_date"]
                else:
                    assert all(body[k] is None for k in FIGURE_KEYS)
                    if status == "none":
                        assert body["candidates"] == []

            # No Customer is ever created by a Query.
            env.session.expire_all()
            customers_after = env.session.scalar(select(func.count()).select_from(Customer))
            assert customers_after == customers_before
        finally:
            app.dependency_overrides.pop(deps.get_settings, None)
            app.dependency_overrides.pop(deps.get_extractor_provider, None)
