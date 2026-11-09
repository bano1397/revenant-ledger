"""PBT-12f: soft-deleting a confirmed entry is balance-neutral.

After DELETE /entries/{id}, the balance equals the balance computed from the
remaining entries alone, and equals the old balance minus the deleted entry's
signed amount.

Each Hypothesis example builds its own in-memory DB and get_db override.

**Validates: Requirements 6.4, 6.5, 12.6**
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

TODAY = date(2025, 1, 1)

entry_specs = st.tuples(
    st.integers(min_value=1, max_value=10**9),
    st.sampled_from(["udhaar", "jama"]),
    st.dates(min_value=date(2020, 1, 1), max_value=date(2024, 12, 31)).map(
        lambda d: d.isoformat()
    ),
)


def _signed(amount: int, entry_type: str) -> int:
    return amount if entry_type == "udhaar" else -amount


@settings(deadline=None)
@given(specs=st.lists(entry_specs, min_size=1, max_size=8), data=st.data())
def test_soft_delete_equals_never_confirmed(specs, data):
    victim_idx = data.draw(st.integers(min_value=0, max_value=len(specs) - 1))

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

        ids = []
        for i, (amount, etype, edate) in enumerate(specs):
            r = client.post(
                "/entries",
                json={
                    "customer_id": cid,
                    "amount_paisa": amount,
                    "entry_type": etype,
                    "entry_date": edate,
                    "source": "manual",
                    "notes": f"n{i}",
                    "initial_status": "confirmed",
                },
            )
            assert r.status_code == 201, r.text
            assert r.json()["status"] == "confirmed"
            ids.append(r.json()["id"])

        session.expire_all()
        old = compute_balance_and_overdue(cid, session, TODAY).balance_paisa
        assert old == sum(_signed(a, t) for a, t, _ in specs)

        d = client.delete(f"/entries/{ids[victim_idx]}")
        assert d.status_code in (200, 204), d.text

        session.expire_all()
        new = compute_balance_and_overdue(cid, session, TODAY).balance_paisa

        remaining = [s for i, s in enumerate(specs) if i != victim_idx]
        expected = sum(_signed(a, t) for a, t, _ in remaining)
        v_amount, v_type, _ = specs[victim_idx]

        assert new == expected
        assert new == old - _signed(v_amount, v_type)
    finally:
        app.dependency_overrides.clear()
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()
