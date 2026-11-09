"""PBT-12d: monthly net_change == udhaar_total - jama_total.

Each Hypothesis example builds its own in-memory DB and get_db override.

**Validates: Requirements 8.1, 8.2, 12.4**
"""
import calendar
import json

from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app


@st.composite
def scenario(draw):
    year = draw(st.integers(min_value=2020, max_value=2025))
    month = draw(st.integers(min_value=1, max_value=12))
    last_day = calendar.monthrange(year, month)[1]
    n_customers = draw(st.integers(min_value=1, max_value=3))
    entry = st.tuples(
        st.integers(min_value=0, max_value=n_customers - 1),
        st.sampled_from(["udhaar", "jama"]),
        st.integers(min_value=1, max_value=10**9),
        st.integers(min_value=1, max_value=last_day),
    )
    entries = draw(st.lists(entry, max_size=15, unique=True))
    return year, month, n_customers, entries


def _run(year, month, n_customers, entries) -> None:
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
        ids = []
        for i in range(n_customers):
            c = client.post("/customers", json={"name": f"Customer {i}"})
            assert c.status_code == 201, c.text
            ids.append(c.json()["id"])

        for ci, etype, amount, day in entries:
            r = client.post(
                "/entries",
                json={
                    "customer_id": ids[ci],
                    "amount_paisa": amount,
                    "entry_type": etype,
                    "entry_date": f"{year:04d}-{month:02d}-{day:02d}",
                    "source": "manual",
                    "initial_status": "confirmed",
                },
            )
            assert r.status_code == 201, r.text

        def check(params, subset):
            udhaar = sum(a for _, t, a, _ in subset if t == "udhaar")
            jama = sum(a for _, t, a, _ in subset if t == "jama")
            resp = client.get("/summary", params=params)
            assert resp.status_code == 200, resp.text
            body = json.loads(resp.text)
            for k in ("udhaar_total_paisa", "jama_total_paisa", "net_change_paisa"):
                assert type(body[k]) is int
            assert body["udhaar_total_paisa"] == udhaar
            assert body["jama_total_paisa"] == jama
            assert body["net_change_paisa"] == udhaar - jama
            assert body["net_change_paisa"] == (
                body["udhaar_total_paisa"] - body["jama_total_paisa"]
            )

        base = {"year": year, "month": month}
        check(base, entries)
        for ci, cid in enumerate(ids):
            check({**base, "customer_id": cid}, [e for e in entries if e[0] == ci])
    finally:
        app.dependency_overrides.clear()
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


@settings(deadline=None)
@given(data=scenario())
def test_pbt_12d_monthly_net_change_equals_udhaar_minus_jama(data):
    _run(*data)
