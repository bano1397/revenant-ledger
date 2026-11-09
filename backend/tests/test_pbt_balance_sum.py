"""PBT-12c: balance == sum(udhaar) - sum(jama), plain integer arithmetic.

Each Hypothesis example builds its own in-memory DB and get_db override.

**Validates: Requirements 7.1, 12.3**
"""
import json

from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app

entry_strategy = st.tuples(
    st.sampled_from(["udhaar", "jama"]),
    st.integers(min_value=1, max_value=10**9),
    st.dates(min_value=__import__("datetime").date(2020, 1, 1),
             max_value=__import__("datetime").date(2025, 12, 31)),
    st.booleans(),  # True -> photo-sourced, confirmed via /confirm
)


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

        for i, (etype, amount, edate, photo) in enumerate(entries):
            payload = {
                "customer_id": cid,
                "amount_paisa": amount,
                "entry_type": etype,
                "entry_date": edate.isoformat(),
            }
            if photo:
                payload.update(
                    source=f"page:{i}:row1",
                    confidence_amount="high",
                    confidence_type="high",
                    confidence_date="high",
                )
            else:
                payload.update(source="manual", initial_status="confirmed")
            created = client.post("/entries", json=payload)
            assert created.status_code == 201, created.text
            if photo:
                conf = client.post(f"/entries/{created.json()['id']}/confirm")
                assert conf.status_code == 200, conf.text

        expected = sum(a for t, a, _, _ in entries if t == "udhaar") - sum(
            a for t, a, _, _ in entries if t == "jama"
        )

        single = client.get(f"/balances/{cid}")
        assert single.status_code == 200, single.text
        got = json.loads(single.text)["balance_paisa"]
        assert type(got) is int
        assert got == expected

        listing = client.get("/balances")
        assert listing.status_code == 200, listing.text
        rows = [r for r in json.loads(listing.text) if r["customer_id"] == cid]
        assert len(rows) == 1
        assert type(rows[0]["balance_paisa"]) is int
        assert rows[0]["balance_paisa"] == expected
    finally:
        app.dependency_overrides.clear()
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


@settings(deadline=None)
@given(entries=st.lists(entry_strategy, min_size=0, max_size=15))
def test_pbt_12c_balance_equals_udhaar_minus_jama(entries):
    _run(entries)
