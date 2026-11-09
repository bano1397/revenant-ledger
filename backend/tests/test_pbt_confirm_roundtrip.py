"""PBT-12g: confirm-then-unconfirm of a photo entry restores the balance.

Each Hypothesis example builds its own in-memory DB and get_db override, so no
function-scoped fixtures are shared across examples.

**Validates: Requirements 13.1, 13.4, 12.7**
"""
from datetime import date

from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.services.balance import compute_balance_and_overdue

TODAY = date(2101, 1, 1)

dates = st.dates(min_value=date(2000, 1, 1), max_value=date(2100, 12, 31)).map(
    lambda d: d.isoformat()
)
entry_specs = st.tuples(
    st.integers(min_value=1, max_value=10**9),
    st.sampled_from(["udhaar", "jama"]),
    dates,
)
manual_specs = st.lists(entry_specs, min_size=0, max_size=6)
photo_specs = st.lists(entry_specs, min_size=1, max_size=6)


@settings(deadline=None)
@given(
    manual=manual_specs,
    photo=photo_specs,
    confirmed_flags=st.lists(st.booleans(), min_size=6, max_size=6),
    pick=st.integers(min_value=0, max_value=5),
)
def test_confirm_then_unconfirm_restores_balance(
    manual, photo, confirmed_flags, pick
):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()

    def _override():
        yield session

    app.dependency_overrides[get_db] = _override
    try:
        client = TestClient(app)
        cust = client.post("/customers", json={"name": "Ali"})
        assert cust.status_code == 201, cust.text
        cid = cust.json()["id"]

        for amount, etype, edate in manual:
            r = client.post(
                "/entries",
                json={
                    "customer_id": cid,
                    "amount_paisa": amount,
                    "entry_type": etype,
                    "entry_date": edate,
                    "source": "manual",
                    "initial_status": "confirmed",
                },
            )
            assert r.status_code == 201, r.text

        photo_ids = []
        for i, (amount, etype, edate) in enumerate(photo):
            r = client.post(
                "/entries",
                json={
                    "customer_id": cid,
                    "amount_paisa": amount,
                    "entry_type": etype,
                    "entry_date": edate,
                    "source": f"page:{i}:uniq",
                    "confidence_amount": "high",
                    "confidence_type": "high",
                    "confidence_date": "high",
                },
            )
            assert r.status_code == 201, r.text
            photo_ids.append(r.json()["id"])

        # Confirm a random subset, except the chosen target which stays proposed.
        target = pick % len(photo_ids)
        for i, eid in enumerate(photo_ids):
            if i != target and confirmed_flags[i]:
                r = client.post(f"/entries/{eid}/confirm")
                # Identical photo entries may collide (409); leave those proposed.
                assert r.status_code in (200, 409), r.text

        target_id = photo_ids[target]
        session.expire_all()
        before = compute_balance_and_overdue(cid, session, TODAY)

        r = client.post(f"/entries/{target_id}/confirm")
        if r.status_code == 409:
            return  # duplicate of an already confirmed entry; nothing to round-trip
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "confirmed"

        r = client.post(f"/entries/{target_id}/unconfirm")
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "proposed"

        session.expire_all()
        after = compute_balance_and_overdue(cid, session, TODAY)

        assert after == before
        assert after.balance_paisa == before.balance_paisa
        assert after.days_overdue == before.days_overdue
        assert after.oldest_unpaid_date == before.oldest_unpaid_date
    finally:
        app.dependency_overrides.clear()
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()
