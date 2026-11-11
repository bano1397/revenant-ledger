"""Property test: queries are read-only and answer from ledger balances.

# Feature: reminders-and-voice, Property 11: Queries are read-only and answer from ledger balances
# PBT-QV-3

**Validates: Requirements 9.7, 9.9, 9.17, 9.18, 11.14**
"""
from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient
from hypothesis import given, strategies as st
from sqlalchemy import select

from app import dependencies as deps
from app.database import Base
from app.main import app
from app.queries.intent import Intent
from app.queries.query_formatter import format_intent
from tests.helpers import make_env, make_settings
from tests.helpers.extractors import FakeExtractorProvider
from tests.helpers.ledger import LedgerSpec, build_ledger, independent_balance
from tests.strategies_reminders import ledger_specs

TODAY = date(2026, 6, 15)
LANGUAGES = ("roman_urdu", "urdu", "english")


def _snapshot(session) -> dict[str, list[tuple]]:
    """Every row of every table (customers, aliases, entries, reminders, settings, audit...)."""
    session.expire_all()
    snap: dict[str, list[tuple]] = {}
    for table in Base.metadata.sorted_tables:
        rows = session.execute(select(table)).all()
        snap[table.name] = sorted(repr(tuple(r)) for r in rows)
    return snap


@st.composite
def _queries(draw, spec: LedgerSpec, ids: list[str]) -> dict:
    """One request body: a formatted intent, a payment statement or free text."""
    language = draw(st.sampled_from(LANGUAGES))
    kind = draw(st.sampled_from(["balance", "total", "top", "free", "payment"]))
    if kind == "balance":
        pool = [c.name for c in spec.customers] + [a for c in spec.customers for a in c.aliases]
        name = draw(st.sampled_from(pool)) if pool and draw(st.booleans()) else draw(
            st.text(alphabet="abcdefgh ", min_size=1, max_size=12)
        )
        try:
            text = format_intent(Intent.balance(name), language)
        except ValueError:
            text = "xyz"
    elif kind == "total":
        text = format_intent(Intent("total_outstanding"), language)
    elif kind == "top":
        text = format_intent(Intent("top_overdue"), language)
    elif kind == "payment":
        text = f"{draw(st.sampled_from(['Ali', 'Ahmed']))} ne 500 diye"
    else:
        text = draw(st.text(min_size=1, max_size=40))
    body: dict = {"text": text if text.strip() else "xyz"}
    if ids and draw(st.booleans()):
        body["customer_id"] = draw(st.sampled_from(ids))
    return body


@given(data=st.data(), spec=ledger_specs())
def test_queries_are_read_only_and_use_ledger_balances(
    tmp_path_factory, data, spec
) -> None:
    cfg = make_settings(tmp_path_factory.mktemp("qv03"))
    with make_env() as env:
        ids = build_ledger(env.session, spec)
        queries = data.draw(st.lists(_queries(spec, ids), min_size=1, max_size=20))

        def oracle(cid: str) -> int:
            index = ids.index(cid)
            return independent_balance(e for e in spec.entries if e.customer_index == index)

        live = [
            i for i, c in enumerate(spec.customers) if not c.deleted
        ]
        total_expected = sum(
            b for b in (oracle(ids[i]) for i in live) if b > 0
        )

        before = _snapshot(env.session)
        app.dependency_overrides[deps.get_settings] = lambda: cfg
        app.dependency_overrides[deps.get_today] = lambda: TODAY
        app.dependency_overrides[deps.get_extractor_provider] = lambda: FakeExtractorProvider(None)
        try:
            client = TestClient(app)
            for body in queries:
                resp = client.post("/queries", json=body)
                if resp.status_code == 404:
                    # customer_id of a soft-deleted Customer: rejected, nothing answered
                    assert resp.json()["error_code"] == "CUSTOMER_NOT_FOUND"
                    continue
                assert resp.status_code == 200, resp.text
                ans = resp.json()
                if ans["balance_paisa"] is not None and ans["customer_id"] in ids:
                    assert ans["balance_paisa"] == oracle(ans["customer_id"])
                if ans["total_outstanding_paisa"] is not None:
                    assert ans["total_outstanding_paisa"] == total_expected
                for item in ans.get("items") or []:
                    assert item["balance_paisa"] == oracle(item["customer_id"])
        finally:
            for dep in (deps.get_settings, deps.get_today, deps.get_extractor_provider):
                app.dependency_overrides.pop(dep, None)

        assert _snapshot(env.session) == before
