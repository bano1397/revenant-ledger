"""PBT-12b: no sequence of API calls yields two confirmed identical photo entries.

Each Hypothesis example builds its own in-memory DB and get_db override, so no
function-scoped fixtures are shared across examples.

**Validates: Requirements 5.1, 5.2**
"""
from datetime import date

from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app

amounts = st.integers(min_value=1, max_value=10**12)
types = st.sampled_from(["udhaar", "jama"])
dates = st.dates(min_value=date(2000, 1, 1), max_value=date(2100, 12, 31)).map(
    lambda d: d.isoformat()
)
sources = st.builds(
    lambda n, s: f"page:{n}:{s}",
    st.integers(min_value=1, max_value=10_000),
    st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789_-", min_size=0, max_size=12),
)
confidences = st.sampled_from(["high", "medium", "low"])


def _error_code(body: dict) -> str:
    detail = body.get("detail", body)
    return detail["error_code"]


@settings(deadline=None)
@given(
    amount=amounts,
    entry_type=types,
    entry_date=dates,
    source=sources,
    conf=confidences,
)
def test_second_identical_photo_entry_cannot_be_confirmed(
    amount, entry_type, entry_date, source, conf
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
        payload = {
            "customer_id": cust.json()["id"],
            "amount_paisa": amount,
            "entry_type": entry_type,
            "entry_date": entry_date,
            "source": source,
            "confidence_amount": conf,
            "confidence_type": conf,
            "confidence_date": conf,
        }
        ids = []
        for _ in range(2):
            r = client.post("/entries", json=payload)
            assert r.status_code == 201, r.text
            ids.append(r.json()["id"])

        first = client.post(f"/entries/{ids[0]}/confirm")
        assert first.status_code == 200, first.text
        assert first.json()["status"] == "confirmed"

        second = client.post(f"/entries/{ids[1]}/confirm")
        assert second.status_code == 409, second.text
        assert _error_code(second.json()) == "DUPLICATE_ENTRY"

        after = client.get(f"/entries/{ids[1]}")
        assert after.status_code == 200
        assert after.json()["status"] == "proposed"
    finally:
        app.dependency_overrides.clear()
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()
