"""PBT-11a: amount_paisa survives API serialisation as an exact JSON integer.

Each Hypothesis example builds its own in-memory DB and get_db override.

**Validates: Requirements 11.1, 11.2, 11.4**
"""
import json
import re

from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app

amounts = st.integers(min_value=1, max_value=2**62)


def _assert_exact_int(response, amount: int) -> None:
    assert response.status_code == 200, response.text
    parsed = json.loads(response.text)["amount_paisa"]
    assert type(parsed) is int  # not float, not bool
    assert parsed == amount
    # Raw token: plain digits, no decimal point or exponent.
    m = re.search(r'"amount_paisa"\s*:\s*([^,}\s]+)', response.text)
    assert m is not None
    assert m.group(1) == str(amount)
    assert "." not in m.group(1) and "e" not in m.group(1).lower()


def _run(amount: int, photo: bool) -> None:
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
        payload = {
            "customer_id": cust.json()["id"],
            "amount_paisa": amount,
            "entry_type": "udhaar",
            "entry_date": "2024-11-05",
        }
        if photo:
            payload.update(
                source="page:1:row1",
                confidence_amount="high",
                confidence_type="high",
                confidence_date="high",
            )
        else:
            payload.update(source="manual", initial_status="confirmed")
        created = client.post("/entries", json=payload)
        assert created.status_code == 201, created.text
        entry_id = created.json()["id"]
        if photo:
            confirmed = client.post(f"/entries/{entry_id}/confirm")
            assert confirmed.status_code == 200, confirmed.text
        fetched = client.get(f"/entries/{entry_id}")
        _assert_exact_int(fetched, amount)
        assert json.loads(fetched.text)["status"] == "confirmed"
    finally:
        app.dependency_overrides.clear()
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


@settings(deadline=None)
@given(amount=amounts)
def test_manual_confirmed_amount_roundtrips_as_exact_integer(amount):
    _run(amount, photo=False)


@settings(deadline=None)
@given(amount=amounts)
def test_photo_confirmed_amount_roundtrips_as_exact_integer(amount):
    _run(amount, photo=True)
