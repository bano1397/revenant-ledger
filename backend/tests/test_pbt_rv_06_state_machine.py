"""Property test for the Reminder state machine.
# Feature: reminders-and-voice, Property 6: Reminder state machine safety
# PBT-RV-6
**Validates: Requirements 1.8, 3.18, 5.6, 5.7, 5.10, 5.13, 5.16, 7.3, 11.10**
"""
from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient
from hypothesis import strategies as st, given
from sqlalchemy import func, select

from app import dependencies as deps
from app.main import app
from app.models.entry import Entry
from app.models.reminder import Reminder
from tests.helpers import make_env, make_settings
from tests.helpers.ledger import CustomerSpec, LedgerSpec, build_ledger, independent_balance

TODAY = date(2026, 6, 15)
N_CUSTOMERS = 3


def reminder_ops():
    """A sequence of 1 to 30 requests over a few customers."""
    c = st.integers(0, N_CUSTOMERS - 1)
    return st.lists(
        st.one_of(
            st.tuples(st.just("draft"), c, st.sampled_from(["urdu", "roman_urdu"])),
            st.tuples(st.just("edit"), c, st.sampled_from(["Salam, please pay.", "  x\n", "ادا کریں"])),
            st.tuples(st.just("discard"), c),
            st.tuples(st.just("approve"), c),
            st.tuples(st.just("approve"), c),
            st.tuples(st.just("dnr"), c, st.booleans()),
            st.tuples(
                st.just("add"), c, st.integers(1, 500_000), st.sampled_from(["udhaar", "jama"]),
                st.integers(1, 28),
            ),
            st.tuples(st.just("delete"), c),
        ),
        min_size=1,
        max_size=30,
    )


def _latest_reminder(session, customer_id: str) -> Reminder | None:
    session.expire_all()
    return session.scalars(
        select(Reminder)
        .where(Reminder.customer_id == customer_id)
        .order_by(Reminder.created_at.desc(), Reminder.id.desc())
    ).first()


@given(reminder_ops())
def test_reminder_state_machine_safety(tmp_path_factory, ops) -> None:
    cfg = make_settings(tmp_path_factory.mktemp("rv06"))
    with make_env() as env:
        session = env.session
        ids = build_ledger(
            session,
            LedgerSpec(customers=tuple(CustomerSpec(name=f"Customer {i}") for i in range(N_CUSTOMERS))),
        )
        app.dependency_overrides[deps.get_settings] = lambda: cfg
        app.dependency_overrides[deps.get_today] = lambda: TODAY
        client = TestClient(app)

        dnr = {cid: False for cid in ids}
        approved_by_request: set[str] = set()
        frozen: dict[str, tuple] = {}
        expected_entries = 0
        try:
            for op in ops:
                kind, idx = op[0], op[1]
                cid = ids[idx]
                if kind == "draft":
                    client.post("/reminders/drafts", json={"customer_id": cid, "language": op[2]})
                elif kind in ("edit", "discard", "approve"):
                    r = _latest_reminder(session, cid)
                    if r is not None:
                        rid = r.id
                        if kind == "edit":
                            client.patch(f"/reminders/{rid}", json={"message_text": op[2]})
                        elif kind == "discard":
                            client.post(f"/reminders/{rid}/discard")
                        else:
                            flag_before = dnr[cid]
                            resp = client.post(f"/reminders/{rid}/approve")
                            if resp.status_code == 200:
                                approved_by_request.add(rid)
                                assert not flag_before  # never approved while Do_Not_Remind
                elif kind == "dnr":
                    resp = client.put(
                        f"/customers/{cid}/reminder-settings", json={"do_not_remind": op[2]}
                    )
                    assert resp.status_code == 200
                    dnr[cid] = op[2]
                elif kind == "add":
                    session.add(
                        Entry(
                            customer_id=cid, amount_paisa=op[2], entry_type=op[3],
                            entry_date=f"2026-05-{op[4]:02d}", status="confirmed",
                            deleted=False, source="manual",
                        )
                    )
                    session.commit()
                    expected_entries += 1
                elif kind == "delete":
                    session.expire_all()
                    entry = session.scalars(
                        select(Entry).where(Entry.customer_id == cid, Entry.deleted.is_(False))
                    ).first()
                    if entry is not None:
                        entry.deleted = True
                        session.commit()

                # ---- invariants after every step ----
                session.expire_all()
                reminders = session.scalars(select(Reminder)).all()
                drafts_per_customer: dict[str, int] = {}
                for r in reminders:
                    assert (r.share_link is not None) == (r.status == "approved")
                    if r.status == "draft":
                        drafts_per_customer[r.customer_id] = drafts_per_customer.get(r.customer_id, 0) + 1
                    if r.status == "approved":
                        assert r.id in approved_by_request
                        snap = (r.message_text, r.balance_paisa, r.oldest_unpaid_date,
                                r.days_overdue, r.share_link, r.approved_at)
                        assert frozen.setdefault(r.id, snap) == snap
                assert all(n <= 1 for n in drafts_per_customer.values())
                # Reminder requests never create or delete entries (only my add ops do).
                assert session.scalar(select(func.count()).select_from(Entry)) == expected_entries
                for cid2 in ids:
                    entries = session.scalars(select(Entry).where(Entry.customer_id == cid2)).all()
                    resp = client.get(f"/balances/{cid2}")
                    assert resp.status_code == 200
                    assert resp.json()["balance_paisa"] == independent_balance(entries)
        finally:
            app.dependency_overrides.pop(deps.get_settings, None)
            app.dependency_overrides.pop(deps.get_today, None)
