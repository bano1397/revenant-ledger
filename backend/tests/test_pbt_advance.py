"""PBT-7c: when sum(jama) > sum(udhaar) the customer is in advance state.

Each Hypothesis example builds its own in-memory DB and get_db override.

**Validates: Requirements 7.6, 7.10**
"""
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app

amount = st.integers(min_value=1, max_value=10**9)
day = st.dates().map(lambda d: d.isoformat())


@st.composite
def advance_entries(draw):
    """Return a list of (entry_type, amount, date) with sum(jama) > sum(udhaar)."""
    udhaars = draw(st.lists(st.tuples(amount, day), max_size=6))
    total = sum(a for a, _ in udhaars)
    first_jama = (total + draw(st.integers(min_value=1, max_value=10**9)), draw(day))
    extra = draw(st.lists(st.tuples(amount, day), max_size=4))
    entries = [("udhaar", a, d) for a, d in udhaars]
    entries += [("jama", a, d) for a, d in [first_jama, *extra]]
    return draw(st.permutations(entries))


def _run(entries) -> None:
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
        for etype, amt, d in entries:
            r = client.post(
                "/entries",
                json={
                    "customer_id": cid,
                    "amount_paisa": amt,
                    "entry_type": etype,
                    "entry_date": d,
                    "source": "manual",
                    "initial_status": "confirmed",
                },
            )
            assert r.status_code == 201, r.text
        resp = client.get(f"/balances/{cid}")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["is_advance"] is True
        assert body["balance_paisa"] < 0
        assert body["days_overdue"] == 0
        assert body["oldest_unpaid_date"] is None
    finally:
        app.dependency_overrides.clear()
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


@settings(deadline=None)
@given(entries=advance_entries())
def test_advance_state_implies_zero_days_overdue(entries):
    _run(entries)
